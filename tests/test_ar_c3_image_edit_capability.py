"""AR-C3 capability fix — image_edit для реального NanoGPT-каталога.

Дефект (инцидент 2026-12-02): единичное редактирование фото отклонялось с
``edit_capability_unknown``, а ``references_available`` было ``0``, хотя
эффективный провайдер (NanoGPT, ``qwen-image-3-pro``) умеет edit.

Корневые причины, проверяемые здесь:
1. ``capability_registry._build_image_edit`` использовал ТОЛЬКО sync-резолв
   ``image_capabilities.resolve_capabilities``; холодный/истёкший кеш отдавал
   консервативный ``unknown`` (``max_input_images=0``) — verified discovery не
   доходил до гейта.
2. ``parse_discovery`` не читал реальные поля каталога/endpoint-конверта
   (``supported_parameters.max_input_images``, ``input_image_constraints``,
   per-endpoint ``input_reference_constraints``), поэтому даже успешный
   discovery давал ``max_input_images=None`` → любые референсы отклонялись.
3. Дедупликация base/references шла только по ``asset_id`` — тот же байт,
   пришедший разными строками реестра (asset_id ≠, sha256 =), отправлялся
   провайдеру дважды.

Каталог в фикстурах — ФРАГМЕНТ реального ответа
``GET /api/v1/image-models?detailed=true`` и
``GET /api/v1/images/models/qwen-image-3-pro/endpoints`` (записан 2026-12-02);
сети в тестах нет. Модельные имена в коде не хардкодятся — это отдельная
проверка.
"""
from __future__ import annotations

import copy
import hashlib
import json
import types

import pytest

from services import capability_registry as caps
from services import hot_config as hot
from services import image_capabilities as icap
from services import image_generation as ig
from services import telegram_send
from services import worker_budget as wb
from services.tool_router import ToolContext, ToolRouter
from tests.test_action_runtime_media import (
    CHAT, ORIGINAL, _asset, _fake_download, _fake_send, _MediaDb, _CaptureAdapter,
)

MODEL = "qwen-image-3-pro"          # только в фикстуре-данных, не в коде
BASE_URL = "https://nano-gpt.com/api/v1"

#: Реальный элемент каталога (поля, влияющие на capability).
CATALOG_ENTRY = {
    "id": MODEL,
    "object": "model",
    "architecture": {"modality": "text+image->image",
                     "input_modalities": ["text", "image"],
                     "output_modalities": ["image"]},
    "capabilities": {"image_generation": True, "image_to_image": True,
                     "inpainting": False, "nsfw": False},
    "supported_parameters": {
        "max_prompt_characters": 800,
        "prompt_length": {"status": "known", "unit": "unicode_code_points",
                          "trim_whitespace": True},
        "resolutions": ["1k", "2k"],
        "max_images": 4,
        "max_output_images": 4,
        "max_input_images": 3,
        "input_image_constraints": {
            "max_items": 3,
            "route": {"max_bytes": 31457280, "formats": ["png", "jpeg"]},
            "provider": {"max_bytes": 10485760, "min_width": 384,
                         "note": "accepts 1-3 reference images"},
        },
    },
}

#: Реальный конверт endpoint-ответа (per-endpoint метаданные внутри списка).
ENDPOINTS_ENVELOPE = {
    "id": MODEL,
    "endpoints": [{
        "provider_name": "Qwen",
        "supported_parameters": {
            "max_prompt_characters": 800,
            "resolutions": ["1k", "2k"],
            "max_input_images": 3,
            "input_image_constraints": {"max_items": 3},
        },
        "supports_streaming": False,
        "input_reference_constraints": {
            "max_items": 3,
            "route": {"max_bytes": 31457280, "formats": ["png", "jpeg"]},
        },
        "capabilities": {"image_generation": True, "image_to_image": True,
                         "inpainting": False, "nsfw": False},
    }],
}


# ── окружение: hot-конфиг + «холодный» sync-кеш + контролируемый discovery ──


class _HotCfg:
    def __init__(self, values):
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)


def _patch_runtime(monkeypatch, *, model=MODEL, base_url=BASE_URL,
                   sync_caps=None, discovery=None):
    """Эффективные настройки чата + контролируемый discovery-контур.

    ``sync_caps`` — ответ sync-резолва (по умолчанию консервативный unknown,
    т.е. ровно холодный кеш прода до фикса). ``discovery`` — что отдаёт
    live-discovery (None = каталог недоступен).
    """
    hot.set_config_cache(_HotCfg({
        "flags.image_generation_module_enabled": True,
        "keys.image_api_key": "test-key",
        "models.image_model": model,
        "models.image_base_url": base_url,
    }))

    async def _module(_chat_id=None):
        return True

    monkeypatch.setattr(ig, "resolve_module_enabled", _module)

    async def _usage(pg=None, scope=None, day=None):
        return []

    async def _limits(chat_id):
        return (200, 60, "default")

    monkeypatch.setattr(wb, "get_usage", _usage)
    monkeypatch.setattr(wb, "image_limits", _limits)

    sync_value = sync_caps if sync_caps is not None else \
        icap.conservative_unknown()

    def _resolve(provider, base_url, model, **kwargs):
        return copy.copy(sync_value)

    monkeypatch.setattr(icap, "resolve_capabilities", _resolve)

    calls: list[dict] = []

    async def _discover(base_url, model, *, chat_id=None):
        calls.append({"base_url": base_url, "model": model})
        return copy.copy(discovery) if discovery is not None else None

    monkeypatch.setattr(icap, "_discover_live", _discover)
    return calls


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    caps.reset_cache()
    icap.reset_cache()
    hot.set_config_cache(None)
    yield
    caps.reset_cache()
    icap.reset_cache()
    hot.set_config_cache(None)


def _verified_from_catalog(entry=None, endpoints=None):
    """caps, которые verified-резолвер получает из реального каталога."""
    return icap.parse_discovery(entry if entry is not None else CATALOG_ENTRY,
                                endpoints if endpoints is not None
                                else ENDPOINTS_ENVELOPE)


def _router(db):
    router = object.__new__(ToolRouter)
    router.deps = types.SimpleNamespace(db=db, aliases=None, memory=None)
    return router


def _patch_provider(monkeypatch, adapter):
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    return adapter


def _fake_send_ok(monkeypatch):
    return _fake_send(monkeypatch)


# ── 1. Разбор реального каталога: capability ready, лимит входов = 3 ───────


def test_nanogpt_catalog_entry_proves_edit_and_three_input_images():
    caps_obj = _verified_from_catalog()
    assert caps_obj.image_edit == icap.TRUE
    assert caps_obj.edit_supported is True
    assert caps_obj.max_input_images == 3
    assert caps_obj.references_available == 2      # 3 входа − 1 база
    assert caps_obj.max_input_bytes == 31457280


def test_catalog_entry_alone_carries_max_input_images():
    """Даже без endpoint-ответа `supported_parameters` содержит лимит."""
    caps_obj = icap.parse_discovery(CATALOG_ENTRY)
    assert caps_obj.image_edit == icap.TRUE
    assert caps_obj.max_input_images == 3


def test_endpoint_envelope_is_parsed_per_endpoint():
    """Конверт `{endpoints:[{input_reference_constraints…}]}` не теряется."""
    caps_obj = icap.parse_discovery({}, ENDPOINTS_ENVELOPE)
    assert caps_obj.max_input_images == 3
    assert caps_obj.image_edit == icap.TRUE


def test_flat_endpoint_dict_contract_still_supported():
    """Исторический/тестовый плоский dict читается как раньше (§13)."""
    caps_obj = icap.parse_discovery({}, {"input_reference_constraints":
                                         {"max_items": 4}})
    assert caps_obj.max_input_images == 4
    assert caps_obj.references_available == 3


def test_text_to_image_constraints_do_not_fake_edit_support():
    """Один только лимит входов НЕ означает edit (честный `no`)."""
    entry = copy.deepcopy(CATALOG_ENTRY)
    entry["capabilities"] = {"image_generation": True, "image_to_image": False,
                             "inpainting": False}
    caps_obj = icap.parse_discovery(entry)
    assert caps_obj.image_edit == icap.FALSE


def test_endpoint_input_constraints_do_not_fake_edit_for_text_to_image():
    """Реальный кейс каталога: text-to-image модель публикует input-limits.

    Endpoint-конверт с `max_input_images`, но `image_to_image=false` обязан
    остаться `no`, а не превратиться в «умеет edit» из-за лимита.
    """
    entry = copy.deepcopy(CATALOG_ENTRY)
    entry["capabilities"] = {"image_generation": True, "image_to_image": False,
                             "inpainting": False}
    envelope = copy.deepcopy(ENDPOINTS_ENVELOPE)
    endpoints_entry = envelope["endpoints"][0]
    endpoints_entry["capabilities"] = {"image_generation": True,
                                       "image_to_image": False,
                                       "inpainting": False}
    caps_obj = icap.parse_discovery(entry, envelope)
    assert caps_obj.image_edit == icap.FALSE
    assert caps_obj.max_input_images == 3


# ── 2. Capability-gate использует verified discovery, а не холодный кеш ────


@pytest.mark.asyncio
async def test_image_edit_capability_ready_from_live_discovery(monkeypatch):
    calls = _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    state = await caps.resolve("image_edit", CHAT)
    assert state.status == caps.STATUS_READY, state
    assert len(calls) == 1                      # ровно одна discovery-попытка


@pytest.mark.asyncio
async def test_capability_gate_sees_unknown_when_catalog_unreachable(
        monkeypatch):
    _patch_runtime(monkeypatch, discovery=None)
    state = await caps.resolve("image_edit", CHAT)
    assert state.status == caps.STATUS_NOT_CONFIGURED
    assert state.reason_code == "edit_capability_unknown"


@pytest.mark.asyncio
async def test_verified_resolver_does_not_repeat_failed_discovery(monkeypatch):
    calls = _patch_runtime(monkeypatch, discovery=None)
    first = await icap.resolve_capabilities_verified(
        "nano-gpt.com", BASE_URL, MODEL, operation=icap.OPERATION_EDIT)
    second = await icap.resolve_capabilities_verified(
        "nano-gpt.com", BASE_URL, MODEL, operation=icap.OPERATION_EDIT)
    assert first.image_edit == icap.UNKNOWN
    assert second.image_edit == icap.UNKNOWN
    assert len(calls) == 1                      # честная неудача кешируется


@pytest.mark.asyncio
async def test_verified_resolver_prefers_cached_verified_result(monkeypatch):
    calls = _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    first = await icap.resolve_capabilities_verified(
        "nano-gpt.com", BASE_URL, MODEL, operation=icap.OPERATION_EDIT)
    second = await icap.resolve_capabilities_verified(
        "nano-gpt.com", BASE_URL, MODEL, operation=icap.OPERATION_EDIT)
    assert first.image_edit == icap.TRUE
    assert second.image_edit == icap.TRUE
    assert second.max_input_images == 3
    assert len(calls) == 1                      # TTL-кеш, без второй сети


@pytest.mark.asyncio
async def test_auto_discovery_not_blocked_by_sync_unknown(monkeypatch):
    """Корневая причина: sync-резолв писал unknown в общий кеш, и auto-
    discovery принимал его за ответ каталога, не делая сетевого вызова."""
    calls = _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    cold = icap.resolve_capabilities("nano-gpt.com", BASE_URL, MODEL)
    assert cold.image_edit == icap.UNKNOWN
    auto = await icap.resolve_capabilities_auto("nano-gpt.com", BASE_URL, MODEL)
    assert auto.image_edit == icap.TRUE
    assert auto.max_input_images == 3
    assert len(calls) == 1


def test_discovery_merge_preserves_learned_prompt_limit():
    """Verified discovery не затирает выученный/наблюдаемый prompt-limit
    (регресс-защита COVER-400)."""
    icap.reset_cache()
    icap.record_runtime_safe_ceiling("p", "https://x/v1", "m", None, 700)
    icap._discovery_put(icap._cache_key("p", "https://x/v1", "m"),
                        icap.parse_discovery(CATALOG_ENTRY))
    caps_obj = icap.resolve_capabilities("p", "https://x/v1", "m")
    assert caps_obj.image_edit == icap.TRUE
    assert caps_obj.prompt_limit.value == 700


# ── 3. Одиночная база: edit проходит БЕЗ референсов даже при unknown max ───


@pytest.mark.asyncio
async def test_single_base_edit_passes_with_unknown_max_input_images(
        monkeypatch):
    unknown_count = icap.conservative_unknown()
    unknown_count.image_edit = icap.TRUE        # verified edit, лимит неизвестен
    unknown_count.max_input_images = None
    assert unknown_count.references_available is None
    _patch_runtime(monkeypatch, discovery=unknown_count)
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    sends = _fake_send_ok(monkeypatch)
    db = _MediaDb({(CHAT, 501): [_asset("a_base", 501)]})
    ctx = ToolContext(CHAT, "измени", bot=object(), reply_to_message_id=501)
    out = await _router(db).dispatch("edit_image", {"prompt": "добавь шляпу"},
                                     ctx)
    payload = json.loads(out)
    assert payload["status"] == "success", out
    assert len(adapter.calls) == 1
    assert len(adapter.calls[0]["image_paths"]) == 1   # только база
    assert adapter.calls[0]["bytes"] == [ORIGINAL]
    assert len(sends) == 1


@pytest.mark.asyncio
async def test_live_nanogpt_real_config_single_base_edit_not_rejected(
        monkeypatch):
    """Регресс инцидента: холодный sync-кеш + живой каталог → не отказ."""
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    _fake_send_ok(monkeypatch)
    db = _MediaDb({(CHAT, 501): [_asset("a_base", 501)]})
    ctx = ToolContext(CHAT, "измени", bot=object(), reply_to_message_id=501)
    out = await _router(db).dispatch("edit_image", {"prompt": "сделай теплее"},
                                     ctx)
    payload = json.loads(out)
    assert payload["status"] == "success", out
    assert len(adapter.calls) == 1


# ── 4. База не дублируется как дополнительный референс ─────────────────────


@pytest.mark.asyncio
async def test_base_asset_is_not_counted_as_reference(monkeypatch):
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    _fake_send_ok(monkeypatch)
    db = _MediaDb({(CHAT, 501): [_asset("a_base", 501)]})
    ctx = ToolContext(CHAT, "измени", bot=object(), reply_to_message_id=501)
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "измени",
                       "references": [{"chat_id": CHAT, "message_id": 501}]},
        ctx)
    payload = json.loads(out)
    assert payload["status"] == "success", out
    assert len(adapter.calls[0]["image_paths"]) == 1


@pytest.mark.asyncio
async def test_same_bytes_from_bot_artifact_and_references_deduped(
        monkeypatch):
    """asset_id различается, sha256 совпадает → провайдеру один источник."""
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    _fake_send_ok(monkeypatch)
    db = _MediaDb()
    artifact = ig.make_artifact(CHAT, ORIGINAL, run_id="r", action_id="a")
    assert artifact is not None
    await ig.persist_artifact(db, artifact)
    db.outputs[(CHAT, 600)] = {
        "output_id": 1, "chat_id": CHAT, "tg_message_id": 600,
        "content_ref": f"artifact:{artifact.asset_id}",
        "delivery_status": "delivered"}
    # Тот же байт в реестре медиа — ДРУГОЙ asset_id, тот же content_hash.
    shared = _asset("a_same_bytes", 501)
    shared["content_hash"] = artifact.sha256
    db.assets[(CHAT, 501)] = [shared]
    ctx = ToolContext(CHAT, "измени", bot=object(), reply_to_message_id=600)
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "измени",
                       "references": [{"chat_id": CHAT, "message_id": 501}]},
        ctx)
    payload = json.loads(out)
    assert payload["status"] == "success", out
    assert len(adapter.calls[0]["image_paths"]) == 1
    assert adapter.calls[0]["bytes"] == [ORIGINAL]


# ── 5. Варианты одного сообщения не считаются референсами ──────────────────


@pytest.mark.asyncio
async def test_variants_of_same_message_are_one_source_not_references(
        monkeypatch):
    """Разные asset_id с одним tg_message_id — варианты (preview/масштаб).

    Провайдеру уходит ОДИН исходник (оригинал), а не база + её же preview,
    который иначе съел бы лимит входных изображений как «референс».
    """
    from services import action_runtime as ar
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    _fake_send_ok(monkeypatch)
    db = _MediaDb({(CHAT, 501): [
        _asset("a_preview", 501, kind="animation_preview"),
        _asset("a_photo", 501, kind="photo"),
    ]})
    ctx = ToolContext(CHAT, "измени", bot=object(), reply_to_message_id=501,
                      run_id="run-variant")
    out = await _router(db).dispatch("edit_image", {"prompt": "измени"}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "success", out
    assert len(adapter.calls[0]["image_paths"]) == 1
    outputs = (getattr(ctx, ar.OUTPUTS_ATTR, None) or {}).get("run-variant")
    assert outputs is not None
    assert [ref.ref_id for ref in outputs.media] == ["a_photo"]


# ── 6. Лимит входов из discovery: 3 → база + 2 референса ───────────────────

@pytest.mark.asyncio
async def test_base_plus_two_references_allowed_with_verified_max(monkeypatch):
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    _fake_send_ok(monkeypatch)
    db = _MediaDb({
        (CHAT, 501): [_asset("a_base", 501)],
        (CHAT, 502): [_asset("a_ref1", 502)],
        (CHAT, 503): [_asset("a_ref2", 503)],
    })
    ctx = ToolContext(CHAT, "объедини", bot=object(), reply_to_message_id=501)
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "объедини",
                       "references": [{"chat_id": CHAT, "message_id": 502},
                                      {"chat_id": CHAT, "message_id": 503}]},
        ctx)
    payload = json.loads(out)
    assert payload["status"] == "success", out
    assert len(adapter.calls[0]["image_paths"]) == 3    # 3 входа = max


@pytest.mark.asyncio
async def test_more_than_max_input_images_rejected_honestly(monkeypatch):
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    sends = _fake_send_ok(monkeypatch)
    db = _MediaDb({
        (CHAT, 501): [_asset("a_base", 501)],
        (CHAT, 502): [_asset("a_ref1", 502)],
        (CHAT, 503): [_asset("a_ref2", 503)],
        (CHAT, 504): [_asset("a_ref3", 504)],
    })
    ctx = ToolContext(CHAT, "объедини", bot=object(), reply_to_message_id=501)
    out = await _router(db).dispatch(
        "edit_image", {"prompt": "объедини",
                       "references": [{"chat_id": CHAT, "message_id": 502},
                                      {"chat_id": CHAT, "message_id": 503},
                                      {"chat_id": CHAT, "message_id": 504}]},
        ctx)
    payload = json.loads(out)
    assert payload["status"] == "error"
    assert payload["reason"] == "references_unsupported"
    assert adapter.calls == []
    assert sends == []


# ── 6. Честный отказ без verified-подтверждения ────────────────────────────


@pytest.mark.asyncio
async def test_unknown_provider_rejects_edit_without_faking_support(
        monkeypatch):
    _patch_runtime(monkeypatch, discovery=None)
    _fake_download(monkeypatch)
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    db = _MediaDb({(CHAT, 501): [_asset("a_base", 501)]})
    ctx = ToolContext(CHAT, "измени", bot=object(), reply_to_message_id=501)
    out = await _router(db).dispatch("edit_image", {"prompt": "измени"}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "error"
    assert payload["reason"] == "edit_capability_unknown"
    assert adapter.calls == []


# ── 7. Никаких модельных хардкодов в capability/исполнении ─────────────────


def test_no_model_specific_hardcodes_in_capability_path():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "services"
    for name in ("image_capabilities.py", "capability_registry.py",
                 "tool_router.py"):
        text = (root / name).read_text(encoding="utf-8").lower()
        assert "qwen" not in text, name
        assert "image-3-pro" not in text, name
