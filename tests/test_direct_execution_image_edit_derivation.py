"""Direct execution: planned ``image_edit`` must become an executed edit step.

Defect (live 2.58.291, test chat tg:17): L1 planned ``image_edit`` and the
capability gate was ready, but ``derive_simple_steps`` had no derivation branch
for ``image_edit``/``edit_image``.  The planned edit therefore never became a
step, the tool loop was not used, and the writer repeated an older "I cannot
edit" claim.  This module pins the missing branch and the root-cause hardening:

* a planned ``image_edit`` derives the EXISTING ``edit_image`` tool step;
* dispatch goes through the real ``ToolRouter`` (authorization/capability/
  artifact/delivery path), never a second edit implementation;
* a photo + edit turn produces one edited artifact and exactly one send;
* a missing source image is an honest tool limitation, not a silent drop;
* a failed ``download_media`` step does not abort the rest of the chain;
* a planned capability without any derivation branch is surfaced as an
  explicit limitation/step result for the writer and the trace.

TEST-LIFECYCLE: CONTRACT owner=epic-living-personality/image-edit-derivation
"""
from __future__ import annotations

import types

import pytest

from services import direct_chat_service as dcs
from services import direct_execution as dx
from services import direct_l1 as l1
from services import image_generation as ig
from services import mca_gates
from services import media_readiness
from services import response_extent as rext
from services import tool_loop
from services import worker_budget as wb
from services.tool_router import ToolContext
from tests.test_action_runtime_media import (
    CHAT,
    ORIGINAL,
    _CaptureAdapter,
    _MediaDb,
    _asset,
    _fake_download,
    _fake_send,
)
from tests.test_ar_c3_image_edit_capability import (
    _patch_provider,
    _patch_runtime,
    _router,
    _verified_from_catalog,
)


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    from services import capability_registry as caps
    from services import hot_config as hot
    from services import image_capabilities as icap

    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    caps.reset_cache()
    icap.reset_cache()
    hot.set_config_cache(None)

    async def _limits(_chat_id):
        return tool_loop.resolve_chain_limits(budgets_enabled=False)

    monkeypatch.setattr(dx, "resolve_chain_limits_for", _limits)
    yield
    caps.reset_cache()
    icap.reset_cache()
    hot.set_config_cache(None)


def _plan(**kwargs):
    base = dict(action="reply", response_act="answer", extent="normal",
                structure="answer", delivery_hint="plain")
    base.update(kwargs)
    return l1.L1Plan(**base)


def _edit_ctx(message_id=501):
    return ToolContext(CHAT, "добавь шляпу", bot=object(),
                       reply_to_message_id=message_id)


def _record_reservation(monkeypatch):
    reserves: list = []
    commits: list = []

    async def _mode(_chat_id):
        return "reserve", "ok"

    async def _reserve(*args, **kwargs):
        reserves.append((args, kwargs))
        return types.SimpleNamespace(ok=True, status="reserved", reason="ok")

    async def _commit(*args, **kwargs):
        commits.append((args, kwargs))
        return True

    monkeypatch.setattr(ig, "image_reserve_mode", _mode)
    monkeypatch.setattr(wb, "reserve_image", _reserve)
    monkeypatch.setattr(wb, "commit_image", _commit)
    return reserves, commits


def test_image_edit_is_derived_as_the_existing_edit_tool_step():
    """RED on base: planned image_edit produced no step at all."""
    plan = _plan(capabilities_needed=("image_edit",))
    steps, limitations = dx.derive_simple_steps(
        plan, query="добавь шляпу", ctx=_edit_ctx(),
        announced={"edit_image"})
    assert [step["tool"] for step in steps] == ["edit_image"]
    assert steps[0]["arguments"]["prompt"] == "добавь шляпу"
    assert not [line for line in limitations if "нет дет. деривации" in line]


@pytest.mark.asyncio
async def test_image_edit_step_dispatches_real_tool_one_artifact_one_send(
        monkeypatch):
    """GREEN contract: real routing, one provider call, one send, no duplicate
    reservation/commit."""
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    sends = _fake_send(monkeypatch)
    reserves, commits = _record_reservation(monkeypatch)
    db = _MediaDb({(CHAT, 501): [_asset("a_base", 501)]})
    plan = _plan(capabilities_needed=("image_edit",))

    result = await dx.run_simple_tools(
        plan=plan, router=_router(db), ctx=_edit_ctx(501),
        query="добавь шляпу", chat_id=CHAT, correlation_id="edit-1",
        announced={"edit_image"})

    assert result is not None
    assert [src.tool for src in result.evidence_sources] == ["edit_image"]
    assert result.evidence_sources[0].status in ("ok", "empty")
    assert len(adapter.calls) == 1
    assert adapter.calls[0]["prompt"] == "добавь шляпу"
    assert len(sends) == 1
    assert db.upserts, "edited artifact must be persisted before delivery"
    # No duplicate debit: exactly one reserve and one commit for one dispatch.
    assert len(reserves) == 1
    assert len(commits) == 1


@pytest.mark.asyncio
async def test_missing_source_image_is_an_honest_limitation(monkeypatch):
    """No source image -> explicit tool error, no provider call, no send."""
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    sends = _fake_send(monkeypatch)
    db = _MediaDb()          # no assets for the replied message
    plan = _plan(capabilities_needed=("image_edit",))

    result = await dx.run_simple_tools(
        plan=plan, router=_router(db), ctx=_edit_ctx(501),
        query="добавь шляпу", chat_id=CHAT, correlation_id="edit-missing",
        announced={"edit_image"})

    assert result is not None, "missing source must not vanish silently"
    src = result.evidence_sources[0]
    assert src.tool == "edit_image"
    assert src.status not in ("ok", "empty")
    assert "no_source_image" in (src.error_code + src.content)
    assert adapter.calls == []
    assert sends == []
    # The tool JSON carries the honest reason; the Writer's pack turns the
    # failed source into an explicit limitation instead of silence.
    pack = dx.build_evidence_pack(result, plan)
    assert any("edit_image" in line and "no_source_image" in line
               for line in pack.limitations), pack.limitations


@pytest.mark.asyncio
async def test_optional_step_failure_does_not_break_the_chain(monkeypatch):
    """A failed optional step is reported; the other step still runs."""
    class _FlakyRouter:
        def __init__(self):
            self.calls: list[str] = []

        async def dispatch(self, name, arguments, ctx):
            self.calls.append(name)
            if name == "download_media":
                raise RuntimeError("media download failed")
            return '{"status": "ok", "message": "health ok"}'

    router = _FlakyRouter()
    plan = _plan(capabilities_needed=("media_download", "health"))

    result = await dx.run_simple_tools(
        plan=plan, router=router, ctx=_edit_ctx(501),
        query="добавь шляпу", chat_id=CHAT, correlation_id="edit-flaky",
        announced={"download_media", "get_bot_health"})

    assert result is not None
    assert "download_media" in router.calls
    assert "get_bot_health" in router.calls
    by_tool = {src.tool: src for src in result.evidence_sources}
    assert by_tool["download_media"].status not in ("ok", "empty")
    assert by_tool["get_bot_health"].status in ("ok", "empty")


@pytest.mark.asyncio
async def test_planned_capability_without_branch_is_visible_to_writer():
    """Root-cause hardening: no derivation branch must not be silent.

    2026-12-02 corrective: ``source_code`` now HAS a derivation branch
    (``read_source_code``) — it was the old example here. The contract under
    test (a planned capability without a branch becomes an explicit
    ``unsupported`` source) is still required, so use ``statistics``: a real
    capability with no tool/derivation (``CAPABILITY_TOOLS["statistics"] == ()``).
    """
    plan = _plan(capabilities_needed=("statistics",))
    steps, limitations = dx.derive_simple_steps(
        plan, query="прочитай код", ctx=None, announced=set())
    assert steps == []
    assert any("statistics" in line for line in limitations)

    result = await dx.run_simple_tools(
        plan=plan, router=_router(_MediaDb()), ctx=None,
        query="прочитай код", chat_id=CHAT, correlation_id="cap-missing",
        announced=set())

    assert result is not None, "unsupported planned capability vanished"
    src = result.evidence_sources[0]
    assert src.tool == "statistics"
    assert src.status == "unsupported"
    assert src.error_code == "no_derivation"
    assert "statistics" in (result.tool_context or "")
    assert any("statistics" in line
               for line in (result.chain_meta.get("limitations") or []))
    pack = dx.build_evidence_pack(result, plan)
    assert any("statistics" in line for line in pack.limitations)


# ── Real photo + caption (the live failing turn) and universal media forms ──

CAPTION = "отредактируй это изображение: сделай фон синим"


def _photo_message(message_id=501, *, caption=CAPTION, reply=None):
    """Minimal aiogram-like photo message for the direct intake seam."""
    photo = types.SimpleNamespace(
        file_id=f"fid_{message_id}", file_unique_id=f"uniq_{message_id}",
        file_size=128, width=4, height=4)
    return types.SimpleNamespace(
        chat=types.SimpleNamespace(id=CHAT),
        message_id=message_id,
        from_user=types.SimpleNamespace(id=777),
        photo=[photo],
        document=None,
        sticker=None,
        animation=None,
        video=None,
        video_note=None,
        caption=caption,
        text=None,
        media_group_id=None,
        reply_to_message=reply,
        quote=None,
    )


def _direct_service(db):
    svc = object.__new__(dcs.DirectChatService)
    svc.db = db
    return svc


class _RegistryDb(_MediaDb):
    """MediaDb whose upsert is immediately visible to the read resolver.

    The shared ``_MediaDb`` fixture records upserts separately from the
    constructor-provided ``assets`` map; a real DB write is visible to the
    next SELECT. This subclass models that for the direct-intake seam.
    """

    async def upsert_media_asset(self, rec):
        asset_id = await super().upsert_media_asset(rec)
        key = (int(rec["chat_id"]), int(rec["tg_message_id"]))
        rows = self.assets.setdefault(key, [])
        rows[:] = [row for row in rows
                   if row.get("asset_id") != asset_id]
        rows.append(dict(rec))
        return asset_id


@pytest.mark.asyncio
async def test_caption_photo_is_registered_before_media_resolution(
        monkeypatch):
    """RED on base: the direct turn never registered the incoming photo, so
    the canonical MediaRef resolver saw no asset and edit_image failed."""
    monkeypatch.setattr(mca_gates, "vision_enabled", lambda: True)
    db = _RegistryDb()
    seen: dict = {}

    async def _prepare(*args, **kwargs):
        seen["own"] = list(db.assets.get((CHAT, 501), []))
        seen["reply"] = list(db.assets.get((CHAT, 502), []))
        return None

    monkeypatch.setattr(media_readiness, "prepare_media_evidence", _prepare)
    svc = _direct_service(db)
    reply = _photo_message(502, caption=None)
    await svc._prepare_turn_media_evidence(
        CHAT, _photo_message(501, reply=reply), query=CAPTION)

    assert db.upserts, "incoming photo not registered"
    assert db.assets.get((CHAT, 501)), "incoming photo not registered"
    assert db.assets.get((CHAT, 502)), "replied photo not registered"
    assert seen["own"], "resolver ran before intake registration"
    assert seen["reply"], "resolver ran before reply intake registration"


def test_history_media_target_uses_resolved_asset_not_trigger_message():
    """A resolved history/adjacent image becomes the tools' media target."""
    state = types.SimpleNamespace(tg_message_id=600)
    readiness = types.SimpleNamespace(assets=(state,))
    trigger = types.SimpleNamespace(message_id=501)
    assert dcs.DirectChatService._resolved_media_target_id(
        trigger, None, own_media=False, readiness=readiness) == 600
    # Own media and reply keep their existing priority.
    assert dcs.DirectChatService._resolved_media_target_id(
        trigger, None, own_media=True, readiness=readiness) == 501
    reply = types.SimpleNamespace(message_id=502)
    assert dcs.DirectChatService._resolved_media_target_id(
        trigger, reply, own_media=False, readiness=readiness) == 502


async def _run_edit(monkeypatch, db, ctx, query=CAPTION):
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    sends = _fake_send(monkeypatch)
    reserves, commits = _record_reservation(monkeypatch)
    plan = _plan(capabilities_needed=("image_edit",))
    result = await dx.run_simple_tools(
        plan=plan, router=_router(db), ctx=ctx, query=query, chat_id=CHAT,
        correlation_id="edit-form", announced={"edit_image"})
    return result, adapter, sends, reserves, commits


@pytest.mark.asyncio
async def test_edit_image_works_for_all_four_real_media_forms(monkeypatch):
    """Caption photo, reply-to-photo, history image, previous tool artifact:
    each resolves a real source through the existing MediaRef path, produces
    one edited artifact, exactly one send, and no duplicate debit."""
    # 1. Incoming photo with caption, through the real direct intake seam.
    db_own = _RegistryDb()
    monkeypatch.setattr(mca_gates, "vision_enabled", lambda: True)

    async def _prepare(*args, **kwargs):
        return None

    monkeypatch.setattr(media_readiness, "prepare_media_evidence", _prepare)
    await _direct_service(db_own)._prepare_turn_media_evidence(
        CHAT, _photo_message(501), query=CAPTION)

    # 2. Reply to a photo, through the same direct intake seam.
    db_reply = _RegistryDb()
    await _direct_service(db_reply)._prepare_turn_media_evidence(
        CHAT,
        _photo_message(501, caption=None,
                       reply=_photo_message(502, caption=None)),
        query="измени это")

    # 3. Image resolved from chat history (canonical readiness target).
    db_history = _MediaDb({(CHAT, 600): [_asset("a_history", 600)]})

    # 4. Artifact produced by a previous tool and delivered by the bot.
    db_artifact = _MediaDb()
    artifact = ig.make_artifact(CHAT, ORIGINAL, run_id="prev-run",
                                action_id="gen")
    assert artifact is not None
    await ig.persist_artifact(db_artifact, artifact)
    db_artifact.outputs[(CHAT, 700)] = {
        "output_id": 1, "chat_id": CHAT, "tg_message_id": 700,
        "content_ref": f"artifact:{artifact.asset_id}",
        "delivery_status": "delivered"}

    cases = (
        ("caption", db_own, ToolContext(
            CHAT, CAPTION, bot=object(), media_target_message_id=501,
            reply_to_message_id=501)),
        ("reply", db_reply, ToolContext(
            CHAT, "измени это", bot=object(), media_target_message_id=502,
            reply_to_message_id=502)),
        ("history", db_history, ToolContext(
            CHAT, "измени это", bot=object(), media_target_message_id=600,
            reply_to_message_id=501)),
        ("artifact", db_artifact, ToolContext(
            CHAT, "измени это", bot=object(), media_target_message_id=700,
            reply_to_message_id=700)),
    )

    for label, db, ctx in cases:
        result, adapter, sends, reserves, commits = await _run_edit(
            monkeypatch, db, ctx, query=ctx.query)
        assert result is not None, label
        assert [src.tool for src in result.evidence_sources] == \
            ["edit_image"], label
        assert result.evidence_sources[0].status in ("ok", "empty"), (
            label, result.tool_context)
        assert len(adapter.calls) == 1, label
        assert len(sends) == 1, label
        assert db.upserts, label
        assert len(reserves) == 1, label
        assert len(commits) == 1, label
        assert rext.media_writer_needed(
            _plan(capabilities_needed=("image_edit",)).to_response_plan(),
            result) is False, label


@pytest.mark.asyncio
async def test_caption_photo_with_download_plan_runs_only_the_edit(
        monkeypatch):
    """The real failing shape: L1 plans media_download + image_edit for a
    photo with caption. Only the edit runs, with the registered source, and
    exactly one image is sent."""
    monkeypatch.setattr(mca_gates, "vision_enabled", lambda: True)

    async def _prepare(*args, **kwargs):
        return None

    monkeypatch.setattr(media_readiness, "prepare_media_evidence", _prepare)
    db = _RegistryDb()
    await _direct_service(db)._prepare_turn_media_evidence(
        CHAT, _photo_message(501), query=CAPTION)

    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    sends = _fake_send(monkeypatch)
    reserves, commits = _record_reservation(monkeypatch)
    plan = _plan(capabilities_needed=("media_download", "image_edit"))

    result = await dx.run_simple_tools(
        plan=plan, router=_router(db), ctx=_edit_ctx(501), query=CAPTION,
        chat_id=CHAT, correlation_id="edit-both",
        announced={"download_media", "edit_image"})

    assert result is not None
    assert [src.tool for src in result.evidence_sources] == ["edit_image"]
    assert result.evidence_sources[0].status in ("ok", "empty")
    assert len(adapter.calls) == 1
    assert len(sends) == 1
    assert len(reserves) == 1 and len(commits) == 1


def test_image_edit_plan_is_media_delivery_and_suppresses_stale_writer():
    """Successful edit → media delivery (no Writer stale text). Failed edit →
    Writer still runs to state the precise reason."""
    plan = _plan(capabilities_needed=("image_edit",), delivery_hint="plain")
    response_plan = plan.to_response_plan()
    assert response_plan.delivery_hint == "media"
    ok_raw = types.SimpleNamespace(
        tool_results=[{"tool": "edit_image", "status": "ok"}])
    bad_raw = types.SimpleNamespace(
        tool_results=[{"tool": "edit_image", "status": "error",
                       "error_code": "no_source_image"}])
    assert rext.media_writer_needed(response_plan, ok_raw) is False
    assert rext.media_writer_needed(response_plan, bad_raw) is True


def test_image_edit_supersedes_redundant_media_download_step():
    """One image operation: edit replaces re-sending the source photo."""
    plan = _plan(capabilities_needed=("media_download", "image_edit"))
    steps, _ = dx.derive_simple_steps(
        plan, query=CAPTION, ctx=_edit_ctx(501),
        announced={"download_media", "edit_image"})
    assert [step["tool"] for step in steps] == ["edit_image"]


@pytest.mark.asyncio
async def test_missing_source_message_is_precise_not_generic(monkeypatch):
    """Honest failure text names the real cause; no third-party substitute."""
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    sends = _fake_send(monkeypatch)
    plan = _plan(capabilities_needed=("image_edit",))
    result = await dx.run_simple_tools(
        plan=plan, router=_router(_MediaDb()), ctx=_edit_ctx(501),
        query=CAPTION, chat_id=CHAT, correlation_id="edit-precise",
        announced={"edit_image"})
    assert result is not None
    assert "Исходное изображение не найдено" in (result.tool_context or "")
    assert adapter.calls == []
    assert sends == []

