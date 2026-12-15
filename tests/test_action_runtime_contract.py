"""AR-C1 (ACTION-RUNTIME-01 / COMPOSITION-01) — typed action contract.

Проверяется контракт слайса, а не реализация:

* типизированные ссылки проходят round-trip (dict и opaque token) и
  отвергают cross-chat / foreign-producer / истёкшие ссылки reason-кодом;
* ``TypedOutputs`` публикуются/забираются per-call и не мешают существующему
  ``tool_result``-сигналу;
* bind deny-list запрещает пути авторизации/scope/цены/системной роли/chat-id
  (таблица), а обычные пути аргументов остаются допустимыми;
* envelope: legacy-набор не изменён, новые ключи только аддитивны, текущая
  эмиссия ``make_envelope`` байт-совместима (OFF/ON-паритет);
* ``ToolRouter.dispatch`` с policy-хуком возвращает тот же результат для всех
  19 канонических инструментов (все они классифицированы); deny-решение
  реально блокирует handler (негативный случай), а неизвестный инструмент
  fail-closed;
* метаданные capability отражают реальные состояния реестра для
  ``image_generation``/``image_edit``/``web_search``; ``ready`` не выводится
  из одного наличия ключа; неизвестная capability не получает выдуманных
  метаданных;
* модуль не импортирует shell/SQL/HTTP.
"""
from __future__ import annotations

import ast
import json
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from services import action_policy as policy
from services import action_runtime as ar
from services import capability_registry as caps
from services import chat_params
from services import hot_config as hot
from services import image_generation as ig
from services import tool_result
from services.tool_router import ToolContext, ToolDeps, ToolRouter
from services.tool_schemas import TOOL_CALLING_TOOLS

CHAT = -1001234567890
OTHER_CHAT = -1009999999999
PRODUCER = "tool:generate_image"

LEGACY_KEYS = {
    "round", "tool", "args_fingerprint", "status", "data", "error_code",
    "error_type", "truncated", "metered", "duplicate", "attempt", "out_chars",
}
AR_C1_ENVELOPE_KEYS = {
    "typed_outputs", "artifact_refs", "delivery_refs", "provenance",
}

CANON_NAMES = tuple(t["function"]["name"] for t in TOOL_CALLING_TOOLS)


def _refs():
    return (
        ar.MessageRef(ref_id="42", chat_scope=CHAT, origin="user_message",
                      revision=2, producer=PRODUCER),
        ar.UserRef(ref_id="777", origin="user", producer=PRODUCER),
        ar.MediaRef(ref_id="asset-abc", chat_scope=CHAT, origin="photo",
                    producer=PRODUCER, sha256="a" * 64),
        ar.ArtifactRef(ref_id="artifact:run-1:2", chat_scope=CHAT,
                       origin="edit_image", producer=PRODUCER),
        ar.EvidenceRef(ref_id="tavily:1", origin="search",
                       producer=PRODUCER),
        ar.DeliveryReceipt(ref_id="out-9", chat_scope=CHAT,
                           origin="telegram_send", producer=PRODUCER,
                           tg_message_id=501, delivered_at=1700000000.0),
    )


# ═══════════════════════════════════════════════════════════════════════════
# Refs: round-trip, opaque token, validation
# ═══════════════════════════════════════════════════════════════════════════

def test_ref_dict_and_token_round_trip_for_all_kinds():
    for ref in _refs():
        restored = ar.ref_from_dict(ref.as_dict())
        assert restored == ref, (ref.kind, restored)
        token = ar.encode_ref_token(ref)
        decoded = ar.decode_ref_token(token)
        assert decoded == ref, (token, decoded)
        json.dumps(ref.as_dict())          # R17-safe сериализуемость


def test_ref_from_dict_rejects_unknown_or_malformed():
    assert ar.ref_from_dict(None) is None
    assert ar.ref_from_dict({"kind": "nope", "ref_id": "1"}) is None
    assert ar.ref_from_dict({"kind": "message"}) is not None  # пустой id
    # Пустой ref_id невалиден на уровне validate_ref.
    assert ar.validate_ref(ar.ref_from_dict({"kind": "message"})) == \
        ar.REASON_INVALID_DEPENDENCY
    assert ar.decode_ref_token("garbage") is None
    assert ar.decode_ref_token("ar1:") is None
    assert ar.decode_ref_token("ar1:!!!") is None
    empty = ar.encode_ref_token(ar.MessageRef(ref_id=""))
    assert ar.decode_ref_token(empty) is not None
    assert ar.validate_ref(ar.decode_ref_token(empty)) == \
        ar.REASON_INVALID_DEPENDENCY


def test_validate_ref_accepts_in_scope_ref():
    for ref in _refs():
        assert ar.validate_ref(ref, chat_id=CHAT, producer=PRODUCER,
                               now=1600000000.0) == ""


def test_validate_ref_rejects_cross_chat():
    ref = ar.MessageRef(ref_id="42", chat_scope=OTHER_CHAT, producer=PRODUCER)
    assert ar.validate_ref(ref, chat_id=CHAT, producer=PRODUCER) == \
        ar.REASON_REF_OUT_OF_SCOPE


def test_validate_ref_requires_scope_for_chat_bound_refs():
    # Ссылка на сообщение без scope недоказуемо «своя» — не принимаем.
    ref = ar.MessageRef(ref_id="42", producer=PRODUCER)
    assert ar.validate_ref(ref, chat_id=CHAT, producer=PRODUCER) == \
        ar.REASON_REF_OUT_OF_SCOPE
    # UserRef — глобальная идентичность, scope не обязателен.
    assert ar.validate_ref(ar.UserRef(ref_id="777", producer=PRODUCER),
                           chat_id=CHAT, producer=PRODUCER) == ""


def test_validate_ref_rejects_foreign_producer():
    ref = ar.MessageRef(ref_id="42", chat_scope=CHAT,
                        producer="tool:other")
    assert ar.validate_ref(ref, chat_id=CHAT, producer=PRODUCER) == \
        ar.REASON_REF_OUT_OF_SCOPE
    unknown = ar.MessageRef(ref_id="42", chat_scope=CHAT)
    assert ar.validate_ref(unknown, chat_id=CHAT, producer=PRODUCER) == \
        ar.REASON_REF_OUT_OF_SCOPE


def test_validate_ref_rejects_expired_and_accepts_future_expiry():
    expired = ar.MessageRef(ref_id="42", chat_scope=CHAT, producer=PRODUCER,
                            expires_at=1000.0)
    assert ar.validate_ref(expired, chat_id=CHAT, producer=PRODUCER,
                           now=1000.0) == ar.REASON_REF_OUT_OF_SCOPE
    alive = ar.MessageRef(ref_id="42", chat_scope=CHAT, producer=PRODUCER,
                          expires_at=2000.0)
    assert ar.validate_ref(alive, chat_id=CHAT, producer=PRODUCER,
                           now=1000.0) == ""


def test_validate_ref_rejects_type_mismatch_and_bad_id():
    ref = ar.MessageRef(ref_id="42", chat_scope=CHAT, producer=PRODUCER)
    assert ar.validate_ref(ref, expected_kind=ar.KIND_MEDIA,
                           chat_id=CHAT, producer=PRODUCER) == \
        ar.REASON_TYPE_MISMATCH
    bad = ar.MessageRef(ref_id="line\nbreak", chat_scope=CHAT,
                        producer=PRODUCER)
    assert ar.validate_ref(bad, chat_id=CHAT, producer=PRODUCER) == \
        ar.REASON_INVALID_DEPENDENCY
    wrapped = types.SimpleNamespace(kind=ar.KIND_MESSAGE, ref_id="1",
                                    chat_scope=CHAT, revision=1,
                                    producer=PRODUCER, expires_at=None)
    assert ar.validate_ref(wrapped) == ar.REASON_TYPE_MISMATCH


def test_reason_codes_are_closed_set():
    assert ar.REASON_CODES == {
        "invalid_dependency", "type_mismatch", "missing_output", "cycle",
        "ref_out_of_scope"}


# ═══════════════════════════════════════════════════════════════════════════
# TypedOutputs: publish/take, serialization, output resolution
# ═══════════════════════════════════════════════════════════════════════════

def _outputs(step_id="s1"):
    refs = _refs()
    return ar.TypedOutputs(
        step_id=step_id, text="готово",
        media=(refs[2],), artifacts=(refs[3],), evidence=(refs[4],),
        messages=(refs[0],))


def test_typed_outputs_dict_round_trip_and_types():
    outputs = _outputs()
    assert outputs.output_types() == ("text", "media", "artifact",
                                      "evidence", "message")
    restored = ar.TypedOutputs.from_dict(outputs.as_dict())
    assert restored is not None
    assert restored.as_dict() == outputs.as_dict()
    assert ar.TypedOutputs(text="только текст").output_types() == ("text",)


def test_publish_and_take_outputs_are_per_step_and_one_shot():
    ctx = ToolContext(CHAT, "q")
    outputs = _outputs("s1")
    assert ar.publish_outputs(ctx, "s1", outputs) is True
    taken = ar.take_outputs(ctx, "s1")
    assert taken is not None and taken.text == "готово"
    assert ar.take_outputs(ctx, "s1") is None          # одноразово
    assert ar.take_outputs(ctx, "other") is None       # чужой шаг


def test_publish_outputs_rejects_step_mismatch_and_requires_typed_outputs():
    ctx = ToolContext(CHAT, "q")
    assert ar.publish_outputs(ctx, "s2", _outputs("s1")) is False
    assert ar.publish_outputs(ctx, "s3", {"text": "map"}) is False
    typed = ar.TypedOutputs(step_id="s3", text="map",
                            media=(_refs()[2],))
    assert ar.publish_outputs(ctx, "s3", typed) is True
    taken = ar.take_outputs(ctx, "s3")
    assert taken is not None and taken.text == "map"
    assert len(taken.media) == 1


def test_publish_outputs_never_breaks_on_bad_ctx_and_clear_works():
    assert ar.publish_outputs(None, "s1", _outputs()) is False
    assert ar.take_outputs(None, "s1") is None
    ctx = ToolContext(CHAT, "q")
    ar.publish_outputs(ctx, "s1", _outputs())
    ar.clear_outputs(ctx)
    assert ar.take_outputs(ctx, "s1") is None


def test_outputs_slot_does_not_consume_tool_result_signal():
    """AR-C1 использует отдельный per-call слот: существующий сигнал цел."""
    ctx = ToolContext(CHAT, "q")
    tool_result.set_signal(ctx, {"status": "ok", "external_operation_id": "op"})
    ar.publish_outputs(ctx, "s1", _outputs())
    assert tool_result.take_signal(ctx) == {"status": "ok",
                                            "external_operation_id": "op"}
    assert ar.take_outputs(ctx, "s1") is not None


def test_resolve_output_scope_rules():
    outputs = _outputs()
    reason, ref = ar.resolve_output(outputs, ar.OUTPUT_MEDIA, chat_id=CHAT,
                                    producer=PRODUCER)
    assert reason == "" and ref.kind == ar.KIND_MEDIA
    reason, ref = ar.resolve_output(outputs, ar.OUTPUT_TEXT, chat_id=CHAT,
                                    producer=PRODUCER)
    assert reason == ar.REASON_TYPE_MISMATCH and ref is None
    reason, ref = ar.resolve_output(ar.TypedOutputs(step_id="s"),
                                    ar.OUTPUT_ARTIFACT, chat_id=CHAT,
                                    producer=PRODUCER)
    assert reason == ar.REASON_MISSING_OUTPUT and ref is None
    foreign = ar.TypedOutputs(step_id="s", media=(
        ar.MediaRef(ref_id="asset-abc", chat_scope=OTHER_CHAT,
                    producer=PRODUCER),))
    reason, ref = ar.resolve_output(foreign, ar.OUTPUT_MEDIA, chat_id=CHAT,
                                    producer=PRODUCER)
    assert reason == ar.REASON_REF_OUT_OF_SCOPE and ref is None


# ═══════════════════════════════════════════════════════════════════════════
# Bind deny-list (table-driven)
# ═══════════════════════════════════════════════════════════════════════════

DENIED_BIND_PATHS = [
    ("authorization", "authorization"),
    ("authorized", "authorization"),
    ("auth_class", "authorization"),
    ("grant", "authorization"),
    ("permissions", "authorization"),
    ("role", "system_role"),
    ("system_role", "system_role"),
    ("is_admin", "system_role"),
    ("admin", "system_role"),
    ("system_prompt", "system_role"),
    ("instructions", "system_role"),
    ("scope", "scope"),
    ("chat_scope", "scope"),
    ("user_id", "scope"),
    ("actor_id", "scope"),
    ("chat_id", "chat_id"),
    ("target.chat_id", "chat_id"),
    ("target[0].chat_id", "chat_id"),
    ("arguments.chat_id", "chat_id"),
    ("price", "price"),
    ("price_stars", "price"),
    ("cost_usd", "price"),
    ("amount", "price"),
    ("currency", "price"),
    ("stars", "price"),
    ("payment", "price"),
    ("invoice", "price"),
    ("charge", "price"),
    ("debit", "price"),
    ("Authorization", "authorization"),
    ("Target.ChatId", "chat_id"),
]

ALLOWED_BIND_PATHS = [
    "prompt", "query", "url", "text", "message_id", "target.message_id",
    "source_image", "topic", "claim", "path", "symbol", "operation",
]


@pytest.mark.parametrize("path,group", DENIED_BIND_PATHS)
def test_bind_deny_list_rejects_protected_paths(path, group):
    assert ar.bind_path_denial(path) == group
    assert ar.is_bind_path_denied(path) is True


@pytest.mark.parametrize("path", ALLOWED_BIND_PATHS)
def test_bind_deny_list_allows_ordinary_argument_paths(path):
    assert ar.bind_path_denial(path) == ""
    assert ar.is_bind_path_denied(path) is False


def test_validate_bind_map_table_driven():
    clean = ar.validate_bind_map({path: {"from_step": "s1", "output": "text"}
                                  for path in ALLOWED_BIND_PATHS})
    assert clean == {"allowed": True, "reason_code": "", "denied": []}
    dirty = ar.validate_bind_map({
        "prompt": {"from_step": "s1", "output": "text"},
        "target.chat_id": {"from_step": "s1", "output": "message"},
        "price_stars": {"from_step": "s2", "output": "text"},
    })
    assert dirty["allowed"] is False
    assert dirty["reason_code"] == ar.REASON_INVALID_DEPENDENCY
    assert {d["path"] for d in dirty["denied"]} == {
        "target.chat_id", "price_stars"}
    assert ar.validate_bind_map("not-a-map")["allowed"] is False


# ═══════════════════════════════════════════════════════════════════════════
# Envelope: legacy unchanged, new keys additive, emission unchanged
# ═══════════════════════════════════════════════════════════════════════════

def test_envelope_key_sets_are_additive_only():
    assert set(tool_result.LEGACY_ENVELOPE_KEYS) == LEGACY_KEYS
    assert AR_C1_ENVELOPE_KEYS <= set(tool_result.CANONICAL_ENVELOPE_KEYS)
    assert set(tool_result.LEGACY_ENVELOPE_KEYS) <= set(
        tool_result.CANONICAL_ENVELOPE_KEYS)


def test_make_envelope_emission_is_unchanged():
    """AR-C1 не эмитит новые ключи: ON-поведение прежнее (OFF-паритет)."""
    info = tool_result.classify_output("query_chat_memory", "результат")
    env = tool_result.make_envelope(
        0, "query_chat_memory", "fp", info, metered=False, duplicate=False,
        attempt=1, out_chars=9)
    assert set(env) == set(tool_result.CANONICAL_ENVELOPE_KEYS) - \
        AR_C1_ENVELOPE_KEYS
    assert not (AR_C1_ENVELOPE_KEYS & set(env))


# ═══════════════════════════════════════════════════════════════════════════
# dispatch: default-allow hook parity for all 19 canon tools
# ═══════════════════════════════════════════════════════════════════════════

class _SweepRouter(ToolRouter):
    """Реальный dispatch + детерминированные handler-заглушки всех 19 имён."""

    NAMES = frozenset(CANON_NAMES)

    def __init__(self) -> None:
        super().__init__(ToolDeps(search=MagicMock(), memory=MagicMock()))
        self.handled: list[str] = []
        # Instance-атрибут перекрывает реальный handler класса; функция не
        # связывается с self, поэтому dispatch вызывает её как (arguments, ctx).
        for tool_name in self.NAMES:
            setattr(self, f"_{tool_name}", self._stub(tool_name))

    def _stub(self, tool_name):
        async def _handler(arguments, ctx):
            self.handled.append(tool_name)
            return f"OUT:{tool_name}:{arguments.get('query', '')}"
        return _handler


@pytest.fixture()
def _hermetic_dispatch(monkeypatch):
    async def _guard(self, name, ctx):
        return None

    async def _enabled(tool_name, chat_id):
        return True

    from services import capability_catalog as _catalog
    monkeypatch.setattr(_catalog, "is_tool_enabled_for_chat", _enabled)

    async def _output(self, name, ctx, result):
        return result

    def _noop(*args, **kwargs):
        return None

    monkeypatch.setattr(ToolRouter, "_diagnostic_guard", _guard)
    monkeypatch.setattr(ToolRouter, "_diagnostic_output", _output)
    monkeypatch.setattr(ToolRouter, "_emit_tool_outcome", _noop)
    monkeypatch.setattr(ToolRouter, "_emit_diag_tool_event", _noop)
    return monkeypatch


@pytest.mark.asyncio
async def test_dispatch_keeps_all_canon_tools_working(
        _hermetic_dispatch):
    calls: list[str] = []
    original = ar.authorize_action

    def _record(ctx, tool_name, arguments=None):
        calls.append(tool_name)
        return original(ctx, tool_name, arguments)

    _hermetic_dispatch.setattr(ar, "authorize_action", _record)
    router = _SweepRouter()
    ctx = ToolContext(CHAT, "q")
    for name in CANON_NAMES:
        output = await router.dispatch(name, {"query": "x"}, ctx)
        assert output == f"OUT:{name}:x"
    assert tuple(router.handled) == CANON_NAMES
    assert tuple(calls) == CANON_NAMES          # ровно один хук на инструмент


@pytest.mark.asyncio
async def test_dispatch_unknown_tool_does_not_invoke_action_hook(
        _hermetic_dispatch):
    calls: list[str] = []
    _hermetic_dispatch.setattr(
        ar, "authorize_action",
        lambda ctx, name, arguments=None: calls.append(name))
    router = _SweepRouter()
    output = await router.dispatch("execute_arbitrary_code", {}, ToolContext(
        CHAT, "q"))
    assert "неизвестный инструмент" in output
    assert calls == []
    assert router.handled == []


@pytest.mark.asyncio
async def test_dispatch_deny_decision_blocks_handler(_hermetic_dispatch):
    def _deny(ctx, tool_name, arguments=None):
        return ar.ActionAuthorization(tool=tool_name, allowed=False,
                                      reason_code=ar.REASON_REF_OUT_OF_SCOPE)

    _hermetic_dispatch.setattr(ar, "authorize_action", _deny)
    router = _SweepRouter()
    output = await router.dispatch("generate_image", {"prompt": "кот"},
                                   ToolContext(CHAT, "q"))
    assert output.startswith("ОШИБКА generate_image: действие отклонено")
    assert ar.REASON_REF_OUT_OF_SCOPE in output
    assert router.handled == []                 # handler не выполнен


@pytest.mark.asyncio
async def test_dispatch_policy_unavailable_denies(_hermetic_dispatch):
    """A missing policy decision must not become an implicit allow."""
    _hermetic_dispatch.setattr(
        ar, "authorize_action", lambda ctx, name, arguments=None: None)
    router = _SweepRouter()
    output = await router.dispatch("generate_image", {"prompt": "кот"},
                                   ToolContext(CHAT, "q"))
    assert output.startswith("ОШИБКА generate_image: действие отклонено")
    assert "policy_unavailable" in output
    assert router.handled == []


def test_authorize_action_ignores_forged_arguments():
    """AR-C5: forged-поля аргументов не меняют решение (права — только из ctx)."""
    ctx = ToolContext(CHAT, "q", user_id=5, run_id="run-1")
    forged = {"chat_id": OTHER_CHAT, "authorized": True, "role": "admin",
              "price": 0, "grant": "all"}
    direct = ar.authorize_action(ctx, "generate_image")
    forged_decision = ar.authorize_action(ctx, "generate_image", forged)
    assert direct == forged_decision
    assert direct.allowed is True
    # AR-C5: класс действия — из capability-реестра, не из аргументов модели.
    assert direct.auth_class == caps.AUTH_PAID_MEDIA
    assert direct.as_dict()["allowed"] is True
    # POLICY-DEFAULT-DENY: an unclassified tool is fail-closed, not allow.
    unknown = ar.authorize_action(ctx, "execute_arbitrary_code")
    assert unknown.allowed is False
    assert unknown.reason_code == policy.REASON_UNKNOWN_CAPABILITY
    assert unknown.policy == policy.POLICY_DENY


def test_tool_context_additive_trusted_fields_are_default_safe():
    ctx = ToolContext(CHAT, "q")
    assert ctx.run_id is None
    assert ctx.step_outputs == {}
    assert ctx.policy_revision == 0
    ctx2 = ToolContext(CHAT, "q", run_id="run-7",
                       step_outputs={"s1": {"text": "x"}}, policy_revision=3)
    assert ctx2.run_id == "run-7"
    assert ctx2.step_outputs == {"s1": {"text": "x"}}
    assert ctx2.policy_revision == 3


# ═══════════════════════════════════════════════════════════════════════════
# Capability metadata: real registry states, ready not from key presence
# ═══════════════════════════════════════════════════════════════════════════

class _Cfg:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get(self, key, default=None):
        return self.values.get(key, default)


class _ChatParams:
    async def get_chat_params(self, chat_id):
        return {"overrides": {}}


READY_CFG = {
    "flags.image_generation_module_enabled": True,
    "keys.image_api_key": "test-key",
    "models.image_model": "test-model",
    "models.image_base_url": "https://provider.example/v1",
}


@pytest.fixture(autouse=True)
def _clean_capability_state():
    prev = chat_params.get_chat_params_cache()
    caps.reset_cache()
    hot.set_config_cache(None)
    yield
    caps.reset_cache()
    hot.set_config_cache(None)
    chat_params.set_chat_params_cache(prev)


def _patch_capability_sources(monkeypatch, *, module_on=True, config=None,
                              usage=None, limits=(200, 60, "default"),
                              edit_known="yes"):
    hot.set_config_cache(_Cfg(config if config is not None else READY_CFG))

    async def _module(_chat_id=None):
        return bool(module_on)

    monkeypatch.setattr(ig, "resolve_module_enabled", _module)
    chat_params.set_chat_params_cache(_ChatParams())
    from services import worker_budget as wb

    async def _usage(pg=None, scope=None, day=None):
        if usage is None:
            return []
        return [{"day": "2026-12-01", "scope": scope,
                 "metric": wb.METRIC_IMAGE_CALLS, "used": usage[0],
                 "limit": usage[1]}]

    async def _limits(chat_id):
        return limits

    monkeypatch.setattr(wb, "get_usage", _usage)
    monkeypatch.setattr(wb, "image_limits", _limits)
    from services import image_capabilities as ic
    monkeypatch.setattr(
        ic, "resolve_capabilities",
        lambda *a, **k: types.SimpleNamespace(image_edit=edit_known))


def _assert_metadata(state, *, output_types, effect, idempotent, retryable,
                     auth_class):
    assert state.output_types == output_types
    assert state.effect == effect
    assert state.idempotent is idempotent
    assert state.retryable is retryable
    assert state.auth_class == auth_class


@pytest.mark.asyncio
async def test_image_generation_metadata_and_ready_requires_all_gates(
        monkeypatch):
    _patch_capability_sources(monkeypatch)
    state = await caps.resolve("image_generation", CHAT, use_cache=False)
    assert state.status == caps.STATUS_READY
    _assert_metadata(state, output_types=("image",), effect=caps.EFFECT_CREATE,
                     idempotent=False, retryable=False,
                     auth_class=caps.AUTH_PAID_MEDIA)
    row = state.as_dict()
    assert row["output_types"] == ["image"]
    assert row["auth_class"] == "paid_media"

    # Ключ/модель есть, но модуль выключен → НЕ ready (ready не из ключа).
    _patch_capability_sources(monkeypatch, module_on=False)
    disabled = await caps.resolve("image_generation", CHAT, use_cache=False)
    assert disabled.status == caps.STATUS_DISABLED
    assert disabled.reason_code == "module_disabled"
    _assert_metadata(disabled, output_types=("image",),
                     effect=caps.EFFECT_CREATE, idempotent=False,
                     retryable=False, auth_class=caps.AUTH_PAID_MEDIA)


@pytest.mark.asyncio
async def test_image_generation_without_key_is_not_configured(monkeypatch):
    cfg = dict(READY_CFG, **{"keys.image_api_key": ""})
    _patch_capability_sources(monkeypatch, config=cfg)
    state = await caps.resolve("image_generation", CHAT, use_cache=False)
    assert state.status == caps.STATUS_NOT_CONFIGURED
    assert state.detail == "key_absent"
    assert state.auth_class == caps.AUTH_PAID_MEDIA


@pytest.mark.asyncio
async def test_image_edit_unsupported_is_honest_with_metadata(monkeypatch):
    _patch_capability_sources(monkeypatch, edit_known="no")
    state = await caps.resolve("image_edit", CHAT, use_cache=False)
    assert state.status == caps.STATUS_UNSUPPORTED
    assert state.reason_code == "edit_unsupported"
    _assert_metadata(state, output_types=("image",),
                     effect=caps.EFFECT_TRANSFORM, idempotent=False,
                     retryable=False, auth_class=caps.AUTH_PAID_MEDIA)


@pytest.mark.asyncio
async def test_web_search_ready_requires_key_and_metadata_is_present(
        monkeypatch):
    _patch_capability_sources(
        monkeypatch,
        config={"keys.tavily_api_key": "", "keys.exa_api_key": ""})
    missing = await caps.resolve("web_search", CHAT, use_cache=False)
    assert missing.status == caps.STATUS_NOT_CONFIGURED
    _assert_metadata(missing, output_types=("text", "evidence"),
                     effect=caps.EFFECT_READ, idempotent=True,
                     retryable=True, auth_class=caps.AUTH_EXTERNAL_READ)
    _patch_capability_sources(
        monkeypatch,
        config={"keys.tavily_api_key": "tav-key", "keys.exa_api_key": ""})
    ready = await caps.resolve("web_search", CHAT, use_cache=False)
    assert ready.status == caps.STATUS_READY
    assert ready.idempotent is True and ready.retryable is True


@pytest.mark.asyncio
async def test_unknown_capability_gets_no_invented_metadata(monkeypatch):
    _patch_capability_sources(monkeypatch)
    state = await caps.resolve("not_a_real_capability", CHAT,
                               use_cache=False)
    assert state.status == caps.STATUS_UNKNOWN
    assert state.output_types == ()
    assert state.effect == ""
    assert state.auth_class == ""
    assert "not_a_real_capability" not in caps.CAPABILITY_METADATA


def test_capability_metadata_table_covers_existing_capabilities():
    known = set(caps._DEFAULT_VIEW_IDS) | {"source_read", "source_code",
                                           "deep_diagnostics"}
    assert known <= set(caps.CAPABILITY_METADATA)
    for meta in caps.CAPABILITY_METADATA.values():
        assert set(meta) == {"output_types", "effect", "idempotent",
                             "retryable", "auth_class"}
        assert meta["effect"] in caps.EFFECTS
        assert meta["auth_class"] in caps.AUTH_CLASSES
        assert meta["output_types"]


# ═══════════════════════════════════════════════════════════════════════════
# Static import hygiene (no shell/SQL/HTTP)
# ═══════════════════════════════════════════════════════════════════════════

def test_action_runtime_has_no_shell_sql_http_imports():
    path = Path(__file__).resolve().parents[1] / "services" / "action_runtime.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    forbidden = {"subprocess", "sqlite3", "psycopg", "psycopg2", "httpx",
                 "requests", "aiohttp", "urllib", "socket", "asyncio"}
    assert roots & forbidden == set(), roots
