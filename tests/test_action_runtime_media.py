"""AR-C3 (ACTION-RUNTIME-01 / COMPOSITION-01) — MEDIA-PRODUCE-DELIVER.

Контракт слайса: производство артефакта отделено от доставки; typed
``MediaRef``/``ArtifactRef``; reply-фото отдаёт провайдеру ОРИГИНАЛЬНЫЕ байты;
альбом — base + 1..N references (без «первого файла»); ранее доставленное ботом
медиа резолвится по ``(chat_id, message_id)`` строго в своём чате; провайдер без
поддержки референсов — честный ``unsupported``; сбой отправки сохраняет
артефакт (``delivery_unknown``) и не повторяет платный вызов; квота
освобождается без списания; на логическое действие — один reserve и ровно один
commit/release (строки image_reservations).

Все провайдеры/транспорт — контролируемые подмены; реальный Telegram не
используется.
"""
from __future__ import annotations

import json
import types
from pathlib import Path

import pytest

from services import action_runtime as ar
from services import bot_output_ledger
from services import capability_registry as caps
from services import hot_config as hot
from services import image_capabilities as icap
from services import image_generation as ig
from services import telegram_send
from services import worker_budget as wb
from services.tool_router import ToolContext, ToolRouter
from tests.test_image_daily_limit_round1026 import make_pg

CHAT = -1009876543210
OTHER = -1001111111111
ORIGINAL = b"\x89PNG\r\n\x1a\nBASE-ORIGINAL-BYTES"
EDITED = b"\x89PNG\r\n\x1a\nEDITED-RESULT"
SENT_ID = 900


# ── контролируемая БД (активы/группы/ledger/artifacts) ─────────────────────


class _Cursor:
    def __init__(self, rows):
        self._rows = list(rows or [])

    async def fetchall(self):
        return list(self._rows)


class _RawDb:
    """Минимальный raw-интерфейс, который использует media_readiness."""

    def __init__(self, owner):
        self.owner = owner

    async def execute(self, sql, params):
        if "media_group_id=?" in sql:
            chat_id, group = params
            rows = [
                dict(asset)
                for (cid, _msg), assets in self.owner.assets.items()
                if int(cid) == int(chat_id)
                for asset in assets
                if str(asset.get("media_group_id") or "") == str(group)
            ]
            rows.sort(key=lambda item: (int(item.get("tg_message_id") or 0),
                                        str(item.get("asset_id") or "")))
            return _Cursor(rows)
        return _Cursor([])


class _MediaDb:
    def __init__(self, assets=None, outputs=None):
        self.assets = {key: [dict(item) for item in value]
                       for key, value in (assets or {}).items()}
        self.outputs = dict(outputs or {})
        self.queried: list[tuple[int, int]] = []
        self.upserts: list[dict] = []
        self.hashes: dict[str, str] = {}
        self.records: list[dict] = []
        self.db = _RawDb(self)

    async def get_media_assets_for_message(self, chat_id, tg_message_id):
        self.queried.append((int(chat_id), int(tg_message_id)))
        return [dict(item) for item in
                self.assets.get((int(chat_id), int(tg_message_id)), [])]

    async def upsert_media_asset(self, rec):
        self.upserts.append(dict(rec))
        return rec["asset_id"]

    async def set_media_asset_content_hash(self, asset_id, content_hash):
        self.hashes[asset_id] = content_hash
        return 1

    async def record_bot_output(self, **kwargs):
        row = dict(kwargs)
        row["output_id"] = len(self.records) + 1
        self.records.append(row)
        return row["output_id"]

    async def get_bot_output_by_tg(self, chat_id, tg_message_id):
        return self.outputs.get((int(chat_id), int(tg_message_id)))


def _asset(asset_id, message_id, *, group="", kind="photo", mime="image/png"):
    return {"asset_id": asset_id, "tg_message_id": message_id,
            "asset_kind": kind, "file_id": f"fid_{asset_id}",
            "file_unique_id": f"uniq_{asset_id}", "mime": mime,
            "media_group_id": group, "size_variant": "default",
            "content_hash": ""}


# ── контролируемые провайдер/транспорт ─────────────────────────────────────


class _CaptureAdapter:
    def __init__(self, *, content=EDITED, ok=True, reason="ok"):
        self.calls: list[dict] = []
        self.content = content
        self.ok = ok
        self.reason = reason

    async def submit_edit(self, *, prompt, model, image_paths, **kwargs):
        from services.media_execution import MediaSubmitResult
        paths = list(image_paths)
        self.calls.append({
            "prompt": prompt, "model": model, "image_paths": paths,
            "bytes": [Path(path).read_bytes() for path in paths],
            "kwargs": dict(kwargs),
        })
        return MediaSubmitResult(ok=self.ok, content=self.content,
                                 reason=self.reason)


def _patch_edit_sources(monkeypatch, *, max_input_images=None,
                        edit_value="yes"):
    cfg = {
        "flags.image_generation_module_enabled": True,
        "keys.image_api_key": "test-key",
        "models.image_model": "test-model",
        "models.image_base_url": "https://nano-gpt.com/api/v1",
    }
    hot.set_config_cache(_HotCfg(cfg))

    async def _module(_chat_id=None):
        return True

    monkeypatch.setattr(ig, "resolve_module_enabled", _module)

    async def _usage(pg=None, scope=None, day=None):
        return []

    async def _limits(chat_id):
        return (200, 60, "default")

    monkeypatch.setattr(wb, "get_usage", _usage)
    monkeypatch.setattr(wb, "image_limits", _limits)

    def _resolve(provider, base_url, model, **kwargs):
        caps_obj = icap.conservative_unknown()
        caps_obj.image_edit = edit_value
        caps_obj.max_input_images = max_input_images
        return caps_obj

    async def _resolve_verified(provider, base_url, model, **kwargs):
        return _resolve(provider, base_url, model, **kwargs)

    monkeypatch.setattr(icap, "resolve_capabilities", _resolve)
    monkeypatch.setattr(icap, "resolve_capabilities_verified",
                        _resolve_verified)


class _HotCfg:
    def __init__(self, values):
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)


def _fake_download(monkeypatch, data=ORIGINAL, mime="image/png"):
    from services import mca_vision

    async def _download(_bot, _file_id, **_kwargs):
        return mca_vision.DownloadedImage(
            data=data, mime=mime, declared_mime=mime, width=4, height=4,
            byte_size=len(data))

    monkeypatch.setattr(mca_vision, "download_telegram_file", _download)


def _fake_send(monkeypatch, *, message_id=SENT_ID, boom=False,
               at_send=None):
    calls: list[dict] = []

    async def _send(bot, chat_id, photo, **kwargs):
        calls.append({"chat_id": chat_id, "kwargs": dict(kwargs)})
        if at_send is not None:
            at_send()
        if boom:
            raise RuntimeError("telegram down")
        return types.SimpleNamespace(message_id=message_id)

    monkeypatch.setattr(telegram_send, "send_photo", _send)
    return calls


def _router(db):
    router = object.__new__(ToolRouter)
    router.deps = types.SimpleNamespace(db=db, aliases=None, memory=None)
    return router


@pytest.fixture(autouse=True)
def _clean_registry(tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    caps.reset_cache()
    hot.set_config_cache(None)
    yield
    caps.reset_cache()
    hot.set_config_cache(None)


# ── COMP-02: reply-photo → MediaRef → original bytes → artifact → receipt ──


@pytest.mark.asyncio
async def test_edit_reply_photo_produces_artifact_before_single_send(
        monkeypatch, tmp_path):
    _patch_edit_sources(monkeypatch, max_input_images=2)
    _fake_download(monkeypatch)
    adapter = _CaptureAdapter()
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    db = _MediaDb({(CHAT, 501): [_asset("a_base", 501)]})
    seen_at_send = {}

    def _at_send():
        # Артефакт существует ДО отправки: durable-файл и строка реестра уже
        # записаны, typed ArtifactRef опубликован.
        seen_at_send["files"] = [p.name for p in ig.artifact_dir().iterdir()]
        seen_at_send["upserts"] = list(db.upserts)
        outputs = (getattr(ctx, ar.OUTPUTS_ATTR, None) or {}).get("run-1")
        seen_at_send["artifacts"] = ([ref.ref_id for ref in outputs.artifacts]
                                     if outputs is not None else [])

    sends = _fake_send(monkeypatch, at_send=_at_send)
    ctx = ToolContext(CHAT, "измени картинку", bot=object(),
                      reply_to_message_id=501, user_id=42,
                      correlation_id="corr-1", run_id="run-1")
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "убери текст"}, ctx)
    payload = json.loads(out)

    assert payload["status"] == "success", out
    assert payload["operation"] == "edit"
    assert payload["message_id"] == SENT_ID
    # Провайдер получил ОРИГИНАЛЬНЫЕ байты в base-пути (не перекодированные).
    assert len(adapter.calls) == 1
    assert adapter.calls[0]["bytes"] == [ORIGINAL]
    # Ровно одна отправка; на момент отправки артефакт уже существовал.
    assert len(sends) == 1
    assert seen_at_send["files"] and seen_at_send["upserts"]
    assert seen_at_send["artifacts"]
    # Typed-выход: MediaRef исходника + ArtifactRef результата.
    outputs = getattr(ctx, ar.OUTPUTS_ATTR)["run-1"]
    assert [ref.ref_id for ref in outputs.media] == ["a_base"]
    artifact_id = outputs.artifacts[0].ref_id
    assert artifact_id == payload["artifact"]["asset_id"]
    assert (ig.artifact_dir() / f"{artifact_id}.png").exists()
    # Receipt: artifact:<asset_id> + реальный tg_message_id.
    assert len(db.records) == 1
    receipt = db.records[0]
    assert receipt["content_ref"] == f"artifact:{artifact_id}"
    assert receipt["tg_message_id"] == SENT_ID
    assert receipt["output_kind"] == "media_caption"
    assert ctx.image_request_handled is True


# ── COMP-03: альбом → base + 1..N references, без «первого файла» ──────────


@pytest.mark.asyncio
async def test_edit_album_passes_base_and_all_references(monkeypatch):
    _patch_edit_sources(monkeypatch, max_input_images=3)
    _fake_download(monkeypatch)
    adapter = _CaptureAdapter()
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    group = "album-1"
    db = _MediaDb({
        (CHAT, 501): [_asset("a_one", 501, group=group)],
        (CHAT, 502): [_asset("a_two", 502, group=group)],
    })
    _fake_send(monkeypatch)
    ctx = ToolContext(CHAT, "сделай оба кадра", bot=object(),
                      reply_to_message_id=501, run_id="run-album")
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "объедини"}, ctx)
    payload = json.loads(out)

    assert payload["status"] == "success", out
    assert payload["references"] == 1
    assert len(adapter.calls) == 1
    assert len(adapter.calls[0]["bytes"]) == 2          # ни один кадр не потерян
    assert adapter.calls[0]["bytes"] == [ORIGINAL, ORIGINAL]
    outputs = getattr(ctx, ar.OUTPUTS_ATTR)["run-album"]
    assert [ref.ref_id for ref in outputs.media] == ["a_one", "a_two"]


@pytest.mark.asyncio
async def test_edit_explicit_references_are_resolved_and_deduped(monkeypatch):
    _patch_edit_sources(monkeypatch, max_input_images=3)
    _fake_download(monkeypatch)
    adapter = _CaptureAdapter()
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    db = _MediaDb({
        (CHAT, 501): [_asset("a_base", 501)],
        (CHAT, 777): [_asset("a_ref", 777)],
    })
    _fake_send(monkeypatch)
    ctx = ToolContext(CHAT, "измени", bot=object(), run_id="run-refs")
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "измени",
                       "target": {"chat_id": CHAT, "message_id": 501},
                       "references": [{"chat_id": CHAT,
                                       "message_id": 777}]}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "success", out
    assert payload["references"] == 1
    assert len(adapter.calls[0]["image_paths"]) == 2
    outputs = getattr(ctx, ar.OUTPUTS_ATTR)["run-refs"]
    assert [ref.ref_id for ref in outputs.media] == ["a_base", "a_ref"]


@pytest.mark.asyncio
async def test_edit_references_multiple_list_items(monkeypatch):
    """Multi-reference список: все элементы реально доходят до провайдера."""
    _patch_edit_sources(monkeypatch, max_input_images=4)
    _fake_download(monkeypatch)
    adapter = _CaptureAdapter()
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    db = _MediaDb({
        (CHAT, 501): [_asset("a_base", 501)],
        (CHAT, 777): [_asset("a_ref_one", 777)],
        (CHAT, 778): [_asset("a_ref_two", 778)],
    })
    _fake_send(monkeypatch)
    ctx = ToolContext(CHAT, "измени", bot=object(), run_id="run-multi")
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "измени",
                       "target": {"chat_id": CHAT, "message_id": 501},
                       "references": [
                           {"chat_id": CHAT, "message_id": 777},
                           {"chat_id": CHAT, "message_id": 778},
                       ]}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "success", out
    assert payload["references"] == 2
    assert len(adapter.calls[0]["image_paths"]) == 3
    outputs = getattr(ctx, ar.OUTPUTS_ATTR)["run-multi"]
    assert [ref.ref_id for ref in outputs.media] == [
        "a_base", "a_ref_one", "a_ref_two"]


@pytest.mark.asyncio
async def test_edit_references_bind_style_mapping_is_list_aware(monkeypatch):
    """AR-C2 F-1: bind-style ``{"0": ref, "1": ref}`` не теряет референсы.

    ``_set_arg`` C2 не list-aware и для ``references[0]`` даёт dict; handler
    обязан валидировать/потреблять такой вход как плотный список.
    """
    _patch_edit_sources(monkeypatch, max_input_images=4)
    _fake_download(monkeypatch)
    adapter = _CaptureAdapter()
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    db = _MediaDb({
        (CHAT, 501): [_asset("a_base", 501)],
        (CHAT, 777): [_asset("a_ref_one", 777)],
        (CHAT, 778): [_asset("a_ref_two", 778)],
    })
    _fake_send(monkeypatch)
    ctx = ToolContext(CHAT, "измени", bot=object(), run_id="run-bind")
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "измени",
                       "target": {"chat_id": CHAT, "message_id": 501},
                       "references": {
                           "0": {"chat_id": CHAT, "message_id": 777},
                           "1": {"chat_id": CHAT, "message_id": 778},
                       }}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "success", out
    assert payload["references"] == 2
    assert len(adapter.calls[0]["image_paths"]) == 3
    outputs = getattr(ctx, ar.OUTPUTS_ATTR)["run-bind"]
    assert [ref.ref_id for ref in outputs.media] == [
        "a_base", "a_ref_one", "a_ref_two"]


@pytest.mark.asyncio
async def test_empty_provider_result_is_not_sent(monkeypatch):
    _patch_edit_sources(monkeypatch, max_input_images=1)
    _fake_download(monkeypatch)
    adapter = _CaptureAdapter(content=b"")
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    db = _MediaDb({(CHAT, 501): [_asset("a_base", 501)]})
    sends = _fake_send(monkeypatch)
    ctx = ToolContext(CHAT, "измени", bot=object(), reply_to_message_id=501)
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "измени"}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "error"
    assert payload["reason"] == "empty"
    assert len(adapter.calls) == 1 and sends == []


# ── COMP-04: ранее доставленное ботом медиа / чужой чат ────────────────────


@pytest.mark.asyncio
async def test_earlier_bot_media_resolves_by_chat_and_message(monkeypatch):
    _patch_edit_sources(monkeypatch, max_input_images=1)
    _fake_download(monkeypatch, data=b"WRONG-REMOTE-BYTES")
    adapter = _CaptureAdapter()
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    db = _MediaDb()
    artifact = ig.make_artifact(CHAT, ORIGINAL, run_id="r", action_id="a")
    assert artifact is not None
    await ig.persist_artifact(db, artifact)
    db.outputs[(CHAT, 600)] = {
        "output_id": 1, "chat_id": CHAT, "tg_message_id": 600,
        "content_ref": f"artifact:{artifact.asset_id}",
        "delivery_status": "delivered"}
    _fake_send(monkeypatch)
    ctx = ToolContext(CHAT, "измени прошлую картинку", bot=object(),
                      reply_to_message_id=600, run_id="run-bot")
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "добавь шляпу"}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "success", out
    assert adapter.calls[0]["bytes"] == [ORIGINAL]


@pytest.mark.asyncio
async def test_foreign_chat_target_is_not_accepted(monkeypatch):
    _patch_edit_sources(monkeypatch, max_input_images=2)
    _fake_download(monkeypatch)
    adapter = _CaptureAdapter()
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    db = _MediaDb({(OTHER, 501): [_asset("a_foreign", 501)]})
    sends = _fake_send(monkeypatch)
    ctx = ToolContext(CHAT, "измени", bot=object(), run_id="run-foreign")
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "измени",
                       "target": {"chat_id": OTHER, "message_id": 501}}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "error"
    assert payload["reason"] == "no_source_image"
    assert adapter.calls == []
    assert sends == []
    assert (OTHER, 501) not in db.queried


# ── COMP-13: провайдер без references — честный unsupported ────────────────


@pytest.mark.asyncio
async def test_provider_without_reference_support_is_honest(monkeypatch):
    _patch_edit_sources(monkeypatch, max_input_images=1)   # references = 0
    _fake_download(monkeypatch)
    adapter = _CaptureAdapter()
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    group = "album-unsupported"
    db = _MediaDb({
        (CHAT, 501): [_asset("a_one", 501, group=group)],
        (CHAT, 502): [_asset("a_two", 502, group=group)],
    })
    sends = _fake_send(monkeypatch)
    ctx = ToolContext(CHAT, "измени оба", bot=object(),
                      reply_to_message_id=501)
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "объедини"}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "error"
    assert payload["reason"] == "references_unsupported"
    assert adapter.calls == []
    assert sends == []


# ── COMP-14/17: сбой доставки и квота ──────────────────────────────────────


@pytest.mark.asyncio
async def test_send_failure_keeps_artifact_and_no_provider_retry(
        monkeypatch, tmp_path):
    _patch_edit_sources(monkeypatch, max_input_images=1)
    _fake_download(monkeypatch)
    adapter = _CaptureAdapter()
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    db = _MediaDb({(CHAT, 501): [_asset("a_base", 501)]})
    sends = _fake_send(monkeypatch, boom=True)
    ctx = ToolContext(CHAT, "измени", bot=object(),
                      reply_to_message_id=501, run_id="run-boom")
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "измени"}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "error"
    assert payload["reason"] == "delivery_unknown"
    assert len(adapter.calls) == 1                 # провайдер не вызван дважды
    assert len(sends) == 1
    asset_id = payload["artifact"]["asset_id"]
    assert (ig.artifact_dir() / f"{asset_id}.png").exists()   # артефакт жив
    assert db.records == []                        # receipt не заявлен
    signal = ctx.tool_result_signal
    assert signal["error_code"] == "delivery_unknown"


# ── COMP-17: квота — reservation released/denied, no debit ─────────────────


@pytest.fixture()
def pg_env(monkeypatch):
    pg, state = make_pg()
    limits = {"global": 200, "chat": 60}

    async def _limit(scope, metric):
        return limits["global"] if scope == "global" else limits["chat"]

    async def _resolve(key, *, chat_id, default):
        return limits["chat"]

    async def _budgets_on(*_args, **_kwargs):
        return True

    from services import budget_gate
    monkeypatch.setattr(wb, "_metric_limit", _limit)
    monkeypatch.setattr(wb, "_resolve_limit", _resolve)
    monkeypatch.setattr(wb, "_chat_tz_name", lambda chat_id: "UTC")
    monkeypatch.setattr(budget_gate, "budgets_enabled", _budgets_on)
    wb.set_worker_budget_pg(pg)
    wb._last_purge_day = ""
    yield state, limits
    wb.set_worker_budget_pg(None)


def _fake_generate(monkeypatch, *, ok=True, content=b"\x89PNG\r\n\x1a\nGEN"):
    calls = {"n": 0}

    async def _generate(prompt, *, chat_id=None, correlation_id=None,
                        consume_budget=True, **_kwargs):
        calls["n"] += 1
        return ig.GenerationResult(ok=ok, reason="ok" if ok else "timeout",
                                   content=content if ok else None,
                                   filename="gen.png")

    monkeypatch.setattr(ig, "generate", _generate)
    return calls


@pytest.mark.asyncio
async def test_quota_denial_releases_nothing_and_does_not_debit(
        pg_env, monkeypatch):
    state, limits = pg_env
    limits["chat"] = 0
    generated = _fake_generate(monkeypatch)
    sends = _fake_send(monkeypatch)
    commits: list = []
    releases: list = []
    orig_commit, orig_release = wb.commit_image, wb.release_image

    async def _commit(*args, **kwargs):
        commits.append(1)
        return await orig_commit(*args, **kwargs)

    async def _release(*args, **kwargs):
        releases.append(1)
        return await orig_release(*args, **kwargs)

    monkeypatch.setattr(wb, "commit_image", _commit)
    monkeypatch.setattr(wb, "release_image", _release)

    result = await ig.generate_and_send(
        object(), CHAT, "кот", reply_to_message_id=1, source="tool")
    assert result.ok is False
    assert result.reason == "budget"
    assert generated["n"] == 0 and sends == []
    assert list(state.res) == [f"{CHAT}:1:tool"]
    assert state.res[f"{CHAT}:1:tool"]["status"] == "denied"
    assert commits == [] and releases == []


@pytest.mark.asyncio
async def test_shared_budget_denial_is_honest(pg_env, monkeypatch):
    state, limits = pg_env
    limits["global"] = 0
    _fake_generate(monkeypatch)
    _fake_send(monkeypatch)
    result = await ig.generate_and_send(
        object(), CHAT, "кот", reply_to_message_id=2, source="tool")
    assert result.ok is False
    assert result.reason == "shared_budget"
    assert state.res[f"{CHAT}:2:tool"]["status"] == "denied"


@pytest.mark.asyncio
async def test_freq_limit_exhausted_is_honest_no_reservation(monkeypatch):
    async def _denied(_chat_id, _user_id):
        return ig.ImageFreqDecision(applied=True, allowed=False,
                                    remaining_seconds=42.0,
                                    reason="denied")

    monkeypatch.setattr(ig, "image_freq_state", _denied)
    _fake_generate(monkeypatch)
    sends = _fake_send(monkeypatch)
    result = await ig.generate_and_send(
        object(), CHAT, "кот", reply_to_message_id=3, source="tool")
    assert result.ok is False
    assert result.reason == "freq_limit"
    assert result.retry_after_seconds == 42.0
    assert sends == []


# ── double-debit guard: один reserve, один commit/release ──────────────────


@pytest.mark.asyncio
async def test_generate_one_reserve_one_commit_no_double_debit(
        pg_env, monkeypatch):
    state, _limits = pg_env
    generated = _fake_generate(monkeypatch)
    sends = _fake_send(monkeypatch, message_id=777)
    commits: list[bool] = []
    releases: list = []
    orig_commit, orig_release = wb.commit_image, wb.release_image

    async def _commit(pg, idem_key, *, delivery_failed=False):
        commits.append(bool(delivery_failed))
        return await orig_commit(pg, idem_key,
                                 delivery_failed=delivery_failed)

    async def _release(*args, **kwargs):
        releases.append(1)
        return await orig_release(*args, **kwargs)

    monkeypatch.setattr(wb, "commit_image", _commit)
    monkeypatch.setattr(wb, "release_image", _release)

    result = await ig.generate_and_send(
        object(), CHAT, "кот", reply_to_message_id=10, source="tool")
    assert result.ok is True
    assert generated["n"] == 1 and len(sends) == 1
    assert list(state.res) == [f"{CHAT}:10:tool"]
    assert state.res[f"{CHAT}:10:tool"]["status"] == "committed"
    assert state.res[f"{CHAT}:10:tool"]["delivery_failed"] is False
    assert commits == [False] and releases == []

    # Повторная обработка того же сообщения: нового reserve/debit/отправки нет.
    replay = await ig.generate_and_send(
        object(), CHAT, "кот", reply_to_message_id=10, source="tool")
    assert replay.ok is True and replay.reason == "already"
    assert generated["n"] == 1 and len(sends) == 1
    assert list(state.res) == [f"{CHAT}:10:tool"]
    assert commits == [False] and releases == []


@pytest.mark.asyncio
async def test_generation_failure_releases_once(pg_env, monkeypatch):
    state, _limits = pg_env
    generated = _fake_generate(monkeypatch, ok=False)
    sends = _fake_send(monkeypatch)
    commits: list = []
    releases: list = []
    orig_commit, orig_release = wb.commit_image, wb.release_image

    async def _commit(*args, **kwargs):
        commits.append(1)
        return await orig_commit(*args, **kwargs)

    async def _release(*args, **kwargs):
        releases.append(1)
        return await orig_release(*args, **kwargs)

    monkeypatch.setattr(wb, "commit_image", _commit)
    monkeypatch.setattr(wb, "release_image", _release)

    result = await ig.generate_and_send(
        object(), CHAT, "кот", reply_to_message_id=11, source="tool")
    assert result.ok is False
    assert generated["n"] == 1 and sends == []
    assert state.res[f"{CHAT}:11:tool"]["status"] == "released"
    assert commits == [] and releases == [1]


@pytest.mark.asyncio
async def test_generate_send_failure_keeps_artifact(monkeypatch):
    _patch_edit_sources(monkeypatch, max_input_images=0)
    monkeypatch.setattr(ig, "image_context_memory_enabled", lambda: False)

    async def _legacy(_chat_id):
        return ("legacy", "test")

    monkeypatch.setattr(ig, "image_reserve_mode", _legacy)
    generated = _fake_generate(monkeypatch)
    _fake_send(monkeypatch, boom=True)
    result = await ig.generate_and_send(
        object(), CHAT, "кот", reply_to_message_id=13, source="tool")
    assert result.ok is False and result.reason == "send_failed"
    assert generated["n"] == 1
    artifact = result.media_artifact
    assert artifact is not None
    assert (ig.artifact_dir() / artifact.filename).exists()


# ── MEME-IMAGE-ONLY + typed generate output ────────────────────────────────


@pytest.mark.asyncio
async def test_generate_tool_is_single_image_turn_with_receipt(monkeypatch):
    _patch_edit_sources(monkeypatch, max_input_images=0)
    monkeypatch.setattr(ig, "image_context_memory_enabled", lambda: False)

    async def _legacy(_chat_id):
        return ("legacy", "test")

    monkeypatch.setattr(ig, "image_reserve_mode", _legacy)
    generated = _fake_generate(monkeypatch, content=EDITED)
    at_send = {}

    def _before_send():
        at_send["files"] = [p.name for p in ig.artifact_dir().iterdir()]

    sends = _fake_send(monkeypatch, message_id=888, at_send=_before_send)
    db = _MediaDb()
    ctx = ToolContext(CHAT, "нарисуй", bot=object(),
                      reply_to_message_id=12, run_id="run-gen")
    out = await _router(db)._generate_image({"prompt": "кот"}, ctx)
    payload = json.loads(out)

    assert payload["status"] == "success"
    assert generated["n"] == 1 and len(sends) == 1
    assert ctx.image_delivered is True          # доставленная картинка = ответ
    assert at_send["files"]                     # артефакт до отправки
    assert db.records and db.records[0]["tg_message_id"] == 888
    outputs = getattr(ctx, ar.OUTPUTS_ATTR)["run-gen"]
    assert outputs.artifacts
    assert ctx.action_delivery_receipt["tg_message_id"] == 888


# ── контракт схемы: опциональные references, канон 19 неизменен ────────────


def test_edit_image_references_optional_and_canon_19():
    from services import tool_schemas
    edit = next(tool for tool in tool_schemas.TOOL_CALLING_TOOLS
                if tool["function"]["name"] == "edit_image")
    props = edit["function"]["parameters"]["properties"]
    refs = props["references"]
    assert refs["type"] == "array"
    assert refs["items"]["required"] == ["chat_id", "message_id"]
    assert set(edit["function"]["parameters"]["required"]) == {"prompt"}
    names = [tool["function"]["name"]
             for tool in tool_schemas.TOOL_CALLING_TOOLS]
    assert len(names) == 19
    assert names[-5] == "edit_image"
