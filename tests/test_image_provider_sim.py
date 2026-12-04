"""IMG-SIM-01 — isolated simulator of the EXTERNAL image provider.

Contract under test (owner directive
`plans/owner_inputs/2026-12-05-image-provider-test-simulation.md`,
project rule `AGENTS.md` §5.1):

* simulation is the default for engineering image tests, but the production
  route is unchanged when the server flag is off;
* only the provider call is simulated (generation POST/GET, CDN download,
  provider discovery); product parsing/routing/artifacts/budgets run real;
* the trusted test context selects the scenario, never the user prompt;
* a lost context fails closed without a paid call (no fallback);
* ordinary users have no activation path;
* financial reserve/commit/release still run for simulated operations.

These are level-A contract tests (real handlers, simulated provider bytes).
"""
from __future__ import annotations

import base64
import json
import pathlib
from unittest.mock import AsyncMock

import httpx
import pytest

from config.settings import Settings
from config.test_environment import TEST_CHAT_ID
from services import agentic_events as ae
from services import budget_gate
from services import worker_budget as wb
from tests.test_image_daily_limit_round1026 import make_pg
from services import cover_style_edit as cse
from services import execution_graph_source as egs
from services import image_capabilities as icap
from services import image_generation as ig
from services import image_provider_sim as sim
from services import media_execution as me


# ── fixtures ───────────────────────────────────────────────────────────────
@pytest.fixture(autouse=True)
def _clean_sim(monkeypatch):
    monkeypatch.setattr(Settings, "IMAGE_PROVIDER_SIMULATION_ENABLED", False)
    monkeypatch.setattr(Settings, "IMAGE_PROVIDER_SIMULATION_STATE", "")
    sim.reset()
    yield
    sim.deactivate()
    sim.reset()


@pytest.fixture
def sim_on(monkeypatch):
    monkeypatch.setattr(Settings, "IMAGE_PROVIDER_SIMULATION_ENABLED", True)


@pytest.fixture
def gen_env(monkeypatch):
    """Real ``generate`` orchestration with deterministic provider config."""
    monkeypatch.setattr(ig, "_consume_budget", AsyncMock(return_value=True))
    monkeypatch.setattr(ig, "_record_image_event", AsyncMock())
    monkeypatch.setattr(
        ig, "_resolve_str",
        lambda key, default: {
            "models.image_base_url": "https://sim.invalid/v1",
            "models.image_model": "sim-model",
            "keys.image_api_key": "",
        }.get(key, default))
    monkeypatch.setattr(ig, "_resolve_bool", lambda key, default: False)
    return monkeypatch


@pytest.fixture
def no_network(monkeypatch):
    """Any real httpx client construction is recorded and then fails."""
    attempts: list[str] = []

    def _bomb(*args, **kwargs):
        attempts.append("AsyncClient")
        raise AssertionError("real network client was constructed")

    monkeypatch.setattr(httpx, "AsyncClient", _bomb)
    return attempts


TEST_CHAT = int(TEST_CHAT_ID)
ORDINARY_CHAT = 123456789


def _activate(op="generate", **kwargs):
    kwargs.setdefault("model", "sim-model")
    kwargs.setdefault("chat_id", 1)
    return sim.activate(sim.SimulationContext(operation=op, **kwargs))


def _real_client(monkeypatch, *, payload: dict, content: bytes | None = None):
    """Install a fake REAL provider client and record every network attempt.

    Used to prove an ordinary user chat still leaves the simulator and reaches
    the provider seam when the global simulation flag is ON.
    """
    calls: list[tuple] = []

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        def _response(self, method, url):
            if content is not None:
                return httpx.Response(
                    200, content=content,
                    headers={"content-type": "image/png"},
                    request=httpx.Request(method, url))
            body = json.dumps(payload).encode()
            return httpx.Response(
                200, content=body,
                headers={"content-type": "application/json"},
                request=httpx.Request(method, url))

        async def request(self, method, url, **kwargs):
            calls.append(("request", method, url))
            return self._response(method, url)

        async def post(self, url, **kwargs):
            calls.append(("post", "POST", url))
            return self._response("POST", url)

        async def get(self, url, **kwargs):
            calls.append(("get", "GET", url))
            return self._response("GET", url)

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    return calls


def _generation_payload(width=8, height=8):
    png = sim.png_bytes(width, height, color=(3, 5, 7))
    return {"created": 1, "data": [
        {"b64_json": base64.b64encode(png).decode()}]}


def _write_png(tmp_path, name, width, height):
    path = tmp_path / name
    path.write_bytes(sim.png_bytes(width, height, color=(10, 20, 30)))
    return str(path)


# ── production route is unchanged ──────────────────────────────────────────
class TestProductionRouteUnchanged:
    def test_disabled_intercept_is_none(self):
        assert sim.simulation_enabled() is False
        assert sim.intercept(sim.OPERATION_GENERATE) is None
        assert sim.intercept(sim.OPERATION_EDIT) is None

    def test_disabled_ignores_stale_durable_state(self, monkeypatch, tmp_path):
        import json
        state = tmp_path / "state.json"
        state.write_text(json.dumps({
            "version": 1,
            "contexts": {"edit": sim.SimulationContext(
                operation="edit").as_dict()}}), encoding="utf-8")
        monkeypatch.setattr(Settings, "IMAGE_PROVIDER_SIMULATION_STATE",
                            str(state))
        assert sim.discovery_capabilities("nanogpt", "m") is None
        assert sim.discovery_endpoints("m") is None

    @pytest.mark.asyncio
    async def test_generate_uses_real_http_when_disabled(self, gen_env,
                                                         monkeypatch):
        calls = []

        async def fake(method, url, *, json_body=None, headers=None,
                       timeout=90.0):
            calls.append((method, url, json_body))
            png = sim.png_bytes(8, 8, color=(1, 1, 1))
            import json as _json
            body = _json.dumps({"data": [{
                "b64_json": base64.b64encode(png).decode()}]}).encode()
            return httpx.Response(
                200, content=body,
                headers={"content-type": "application/json"},
                request=httpx.Request(method, url))

        monkeypatch.setattr(ig, "_http_request", fake)
        res = await ig.generate("кот", chat_id=1)
        assert res.ok and res.content
        assert calls and calls[0][0] == "POST"
        assert sim.calls() == []            # simulator never engaged

    @pytest.mark.asyncio
    async def test_edit_uses_real_http_when_disabled(self, monkeypatch,
                                                     tmp_path):
        calls = []

        async def fake_post(url, payload, headers, timeout, chat_id=None):
            calls.append((url, payload))
            return httpx.Response(
                200, content=sim.png_bytes(8, 8, color=(1, 1, 1)),
                headers={"content-type": "image/png"},
                request=httpx.Request("POST", url))

        monkeypatch.setattr(cse, "_post_json", fake_post)
        base = _write_png(tmp_path, "base.png", 20, 20)
        res = await cse.edit_image("x", base_image_path=base,
                                   reference_paths=[], base_url="https://x/v1",
                                   model="m", chat_id=1)
        assert res.ok and calls and sim.calls() == []


# ── generation ─────────────────────────────────────────────────────────────
class TestGeneration:
    @pytest.mark.asyncio
    async def test_success_b64(self, sim_on, gen_env):
        token = _activate(width=96, height=64, response_form=sim.FORM_B64)
        try:
            res = await ig.generate("кот в шляпе", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok and res.reason in ("", "ok")
        assert res.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert ig.sniff_image_mime(res.content) == "image/png"
        assert sim._image_size(res.content) == (96, 64)
        call = sim.calls()[0]
        assert call.operation == "generate"
        assert call.prompt == "кот в шляпе"
        assert call.model == "sim-model"
        assert call.params["n"] == 1
        assert call.params["size"] == [96, 64]
        assert call.provider_call_id.startswith("sim_")

    @pytest.mark.asyncio
    async def test_success_url_and_jpeg(self, sim_on, gen_env):
        token = _activate(width=120, height=90, response_form=sim.FORM_URL,
                          image_format=sim.FORMAT_JPEG)
        try:
            res = await ig.generate("море", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok and res.content
        assert sim._image_size(res.content) == (120, 90)
        if sim.jpeg_bytes(8, 8, color=(1, 1, 1)) is not None:
            assert res.content[:2] == b"\xff\xd8"
        else:
            assert res.content[:8] == b"\x89PNG\r\n\x1a\n"

    @pytest.mark.asyncio
    async def test_get_mode_parses_prompt_from_url(self, sim_on, gen_env):
        gen_env.setattr(ig, "_resolve_bool", lambda key, default: True)
        token = _activate(width=40, height=30)
        try:
            res = await ig.generate("кот в шляпе", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok and sim._image_size(res.content) == (40, 30)
        assert sim.calls()[0].prompt == "кот в шляпе"

    @pytest.mark.asyncio
    async def test_delay_is_controllable(self, sim_on, gen_env):
        import time
        token = _activate(delay_seconds=0.05, width=8, height=8)
        started = time.monotonic()
        try:
            res = await ig.generate("x", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok
        assert time.monotonic() - started >= 0.045


    @pytest.mark.asyncio
    async def test_success_jpeg_scenario_forces_jpeg(self, sim_on, gen_env):
        token = _activate(scenario=sim.SCENARIO_SUCCESS_JPEG,
                          image_format=sim.FORMAT_PNG, width=24, height=16)
        try:
            res = await ig.generate("x", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok and sim._image_size(res.content) == (24, 16)
        if sim.jpeg_bytes(8, 8, color=(1, 1, 1)) is not None:
            assert res.content[:2] == b"\xff\xd8"
        else:
            assert res.content[:8] == b"\x89PNG\r\n\x1a\n"

    @pytest.mark.asyncio
    async def test_download_failure_after_successful_post(self, sim_on,
                                                          gen_env):
        token = _activate(response_form=sim.FORM_URL,
                          download_scenario=sim.SCENARIO_NETWORK)
        try:
            res = await ig.generate("кот", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok is False and res.reason == "network"

    @pytest.mark.asyncio
    async def test_empty_download(self, sim_on, gen_env):
        token = _activate(response_form=sim.FORM_URL,
                          download_scenario=sim.SCENARIO_EMPTY)
        try:
            res = await ig.generate("кот", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok is False and res.reason == "empty"

    @pytest.mark.asyncio
    async def test_adapter_submit_generation(self, sim_on, gen_env):
        from services.media_execution import detect_adapter
        token = _activate(width=16, height=16)
        try:
            adapter = detect_adapter("https://sim.invalid/v1")
            res = await adapter.submit_generation(
                prompt="кот", model="sim-model", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok and res.content
        assert sim.calls()[0].prompt == "кот"


# ── generation error classes ───────────────────────────────────────────────
_GEN_ERRORS = [
    (sim.SCENARIO_402, "payment_required"),
    (sim.SCENARIO_429, "rate_limited"),
    (sim.SCENARIO_500, "http_500"),
    (sim.SCENARIO_503, "unavailable"),
    (sim.SCENARIO_TEMP_UNAVAILABLE, "unavailable"),
    (sim.SCENARIO_NETWORK, "network"),
    (sim.SCENARIO_TIMEOUT, "timeout"),
    (sim.SCENARIO_INDETERMINATE, "network"),
    (sim.SCENARIO_BAD_JSON, "bad_json"),
    (sim.SCENARIO_NO_IMAGE, "no_url"),
    (sim.SCENARIO_BAD_B64, "bad_b64"),
    (sim.SCENARIO_EMPTY, "empty"),
    (sim.SCENARIO_REFS_UNSUPPORTED, "bad_request"),
]


class TestGenerationErrors:
    @pytest.mark.parametrize("scenario,reason", _GEN_ERRORS)
    @pytest.mark.asyncio
    async def test_error_class(self, sim_on, gen_env, scenario, reason):
        token = _activate(scenario=scenario)
        try:
            res = await ig.generate("кот", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok is False
        assert res.reason == reason
        assert res.content is None

    @pytest.mark.asyncio
    async def test_corrupted_file_is_delivered_as_payload(self, sim_on,
                                                          gen_env):
        token = _activate(scenario=sim.SCENARIO_CORRUPTED)
        try:
            res = await ig.generate("кот", chat_id=1)
        finally:
            sim.deactivate(token)
        # The provider returned 200 bytes; the simulator does not fake a
        # product-side validation.  The product's sniffer honestly rejects it.
        assert res.ok is True
        assert res.content.startswith(b"TEST/SIMULATED")
        assert ig.sniff_image_mime(res.content) == ""

    @pytest.mark.asyncio
    async def test_unsupported_format_is_delivered_as_payload(self, sim_on,
                                                              gen_env):
        token = _activate(scenario=sim.SCENARIO_UNSUPPORTED_FORMAT)
        try:
            res = await ig.generate("кот", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok is True
        assert res.content.startswith(b"II*")
        assert ig.sniff_image_mime(res.content) == ""

    @pytest.mark.asyncio
    async def test_transient_retry_sequence(self, sim_on, gen_env):
        token = _activate(attempts=[sim.SCENARIO_429, sim.SCENARIO_SUCCESS])
        try:
            res = await ig.generate("кот", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok is True
        assert [c.scenario for c in sim.calls()] == ["error_429", "success"]


# ── edit ───────────────────────────────────────────────────────────────────
class TestEdit:
    @pytest.mark.asyncio
    async def test_edit_with_references(self, sim_on, tmp_path):
        base = _write_png(tmp_path, "base.png", 80, 60)
        ref1 = _write_png(tmp_path, "r1.png", 40, 40)
        ref2 = _write_png(tmp_path, "r2.png", 50, 30)
        token = _activate("edit", response_form=sim.FORM_B64)
        try:
            res = await cse.edit_image(
                "сделай синим", base_image_path=base,
                reference_paths=[ref1, ref2], base_url="https://sim.invalid/v1",
                model="sim-model", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok and res.content
        assert cse._image_magic_ok(res.content)
        # Output size follows the real source image -> the input reached the
        # provider; the coloured bands prove references arrived.
        assert sim._image_size(res.content) == (80, 60)
        call = sim.calls()[0]
        assert call.operation == "edit"
        assert call.prompt == "сделай синим"
        assert call.params["references"] == 3
        assert call.reference_order == [1, 2, 3]
        assert len(call.reference_sha256) == 3
        expected = [base64.b64decode(
            cse._data_url(p).split(",", 1)[1]) for p in (base, ref1, ref2)]
        import hashlib
        assert call.reference_sha256 == [
            hashlib.sha256(b).hexdigest() for b in expected]

    @pytest.mark.asyncio
    async def test_edit_url_download(self, sim_on, tmp_path):
        base = _write_png(tmp_path, "base.png", 32, 24)
        token = _activate("edit", response_form=sim.FORM_URL)
        try:
            res = await cse.edit_image(
                "x", base_image_path=base, reference_paths=[],
                base_url="https://sim.invalid/v1", model="sim-model",
                chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok and res.content
        assert sim._image_size(res.content) == (32, 24)

    @pytest.mark.asyncio
    async def test_references_unsupported(self, sim_on, tmp_path):
        base = _write_png(tmp_path, "base.png", 20, 20)
        ref = _write_png(tmp_path, "r.png", 20, 20)
        token = _activate("edit", scenario=sim.SCENARIO_REFS_UNSUPPORTED)
        try:
            res = await cse.edit_image(
                "x", base_image_path=base, reference_paths=[ref],
                base_url="https://sim.invalid/v1", model="sim-model",
                chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok is False
        assert res.reason == "bad_request"
        assert res.meta.get("provider_error")

    @pytest.mark.asyncio
    async def test_edit_corrupted_payload(self, sim_on, tmp_path):
        base = _write_png(tmp_path, "base.png", 20, 20)
        token = _activate("edit", scenario=sim.SCENARIO_CORRUPTED)
        try:
            res = await cse.edit_image(
                "x", base_image_path=base, reference_paths=[],
                base_url="https://sim.invalid/v1", model="sim-model",
                chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok is True
        assert res.content.startswith(b"TEST/SIMULATED")
        assert cse._image_magic_ok(res.content) is False

    @pytest.mark.asyncio
    async def test_edit_empty_download_has_no_content(self, sim_on, tmp_path):
        base = _write_png(tmp_path, "base.png", 20, 20)
        token = _activate("edit", scenario=sim.SCENARIO_EMPTY)
        try:
            res = await cse.edit_image(
                "x", base_image_path=base, reference_paths=[],
                base_url="https://sim.invalid/v1", model="sim-model",
                chat_id=1)
        finally:
            sim.deactivate(token)
        # edit_image returns the empty download; the tool layer rejects it as
        # `empty` before any send (covered by the product, not simulated).
        assert not res.content


    @pytest.mark.asyncio
    async def test_adapter_submit_edit(self, sim_on, tmp_path):
        from services.media_execution import detect_adapter
        base = _write_png(tmp_path, "base.png", 24, 18)
        token = _activate("edit")
        try:
            adapter = detect_adapter("https://sim.invalid/v1")
            res = await adapter.submit_edit(
                prompt="x", model="sim-model", image_paths=[base],
                chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok and res.content
        assert sim.calls()[0].operation == "edit"
        assert sim._image_size(res.content) == (24, 18)


# ── fail closed on lost context ────────────────────────────────────────────
class TestFailClosed:
    def test_intercept_raises_when_enabled_without_context(self, sim_on):
        with pytest.raises(sim.SimulationContextLost):
            sim.intercept(sim.OPERATION_GENERATE)
        with pytest.raises(sim.SimulationContextLost):
            sim.intercept(sim.OPERATION_EDIT)

    @pytest.mark.asyncio
    async def test_generate_no_paid_fallback(self, sim_on, gen_env,
                                             no_network):
        # Canonical «Тестовая» is the test scope: losing its context must fail
        # closed, never fall through to the paid provider.
        res = await ig.generate("кот", chat_id=TEST_CHAT)
        assert res.ok is False
        assert res.reason == "simulation_context_lost"
        assert sim.calls() == []
        assert no_network == []

    @pytest.mark.asyncio
    async def test_edit_no_paid_fallback(self, sim_on, no_network, tmp_path):
        base = _write_png(tmp_path, "base.png", 20, 20)
        res = await cse.edit_image(
            "x", base_image_path=base, reference_paths=[],
            base_url="https://sim.invalid/v1", model="sim-model",
            chat_id=TEST_CHAT)
        assert res.ok is False
        assert res.reason == "simulation_context_lost"
        assert sim.calls() == []
        assert no_network == []

    @pytest.mark.asyncio
    async def test_wrong_operation_context_is_lost(self, sim_on, gen_env,
                                                   no_network):
        token = _activate("edit")
        try:
            res = await ig.generate("кот", chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.reason == "simulation_context_lost"
        assert sim.calls() == []
        assert no_network == []


# ── scenario is trusted context, never the prompt ──────────────────────────
class TestScenarioNotFromPrompt:
    @pytest.mark.asyncio
    async def test_error_word_in_prompt_does_not_change_scenario(self, sim_on,
                                                                 gen_env):
        token = _activate(scenario=sim.SCENARIO_SUCCESS, width=8, height=8)
        try:
            res = await ig.generate("error_402 payment required timeout",
                                    chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok is True
        assert sim.calls()[0].scenario == "success"

    @pytest.mark.asyncio
    async def test_success_word_in_prompt_does_not_change_scenario(self, sim_on,
                                                                   gen_env):
        token = _activate(scenario=sim.SCENARIO_402)
        try:
            res = await ig.generate("success please draw a happy cat",
                                    chat_id=1)
        finally:
            sim.deactivate(token)
        assert res.ok is False and res.reason == "payment_required"
        assert sim.calls()[0].scenario == "error_402"


# ── durability / restart ───────────────────────────────────────────────────
class TestDurableContext:
    @pytest.mark.asyncio
    async def test_context_survives_contextvar_reset(self, monkeypatch,
                                                     tmp_path, gen_env):
        state = tmp_path / "sim_state.json"
        monkeypatch.setattr(Settings, "IMAGE_PROVIDER_SIMULATION_ENABLED", True)
        monkeypatch.setattr(Settings, "IMAGE_PROVIDER_SIMULATION_STATE",
                            str(state))
        token = sim.activate(sim.SimulationContext(
            operation="generate", scenario="success", width=16, height=16,
            chat_id=1))
        try:
            # Simulate a process restart: the in-process contextvar is gone,
            # the durable trusted marker remains.
            sim._ACTIVE.set(None)
            sim._DURABLE_CACHE["mtime"] = None
            sim._DURABLE_CACHE["contexts"] = None
            res = await ig.generate("кот", chat_id=1)
            assert res.ok and sim._image_size(res.content) == (16, 16)
        finally:
            sim.deactivate(token)
        assert not state.exists()


# ── isolation from other models / no user activation ───────────────────────
class TestIsolation:
    _ALLOWED = {
        "services/image_provider_sim.py",
        "services/image_generation.py",
        "services/cover_style_edit.py",
        "services/media_execution.py",
        "services/image_capabilities.py",
        # Finance isolation: the reserve seam asks whether this operation is
        # a test operation so it never charges the shared production cap. It
        # does not activate the simulator.
        "services/worker_budget.py",
    }

    def test_no_user_activation_path(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        offenders = []
        for base in ("handlers", "web", "services"):
            for path in (root / base).rglob("*.py"):
                rel = path.relative_to(root).as_posix()
                if rel in self._ALLOWED:
                    continue
                text = path.read_text(encoding="utf-8", errors="ignore")
                if "image_provider_sim" in text:
                    offenders.append(rel)
        assert offenders == [], offenders

    def test_not_applied_to_text_vision_or_memory(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        for rel in ("services/llm_client.py", "services/mca_vision.py",
                    "services/embedding_control_plane.py",
                    "services/memory_search.py", "services/scheduler.py"):
            text = (root / rel).read_text(encoding="utf-8", errors="ignore")
            assert "image_provider_sim" not in text, rel

    def test_finance_seam_does_not_activate_simulator(self):
        # worker_budget only asks "is this a test operation?"; it has no
        # activation/deactivation path, so the allowlist above is not a
        # backdoor for user-driven simulation.
        path = pathlib.Path(__file__).resolve().parents[1] / \
            "services" / "worker_budget.py"
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert ".activate(" not in text
        assert "deactivate(" not in text

    def test_no_simulation_tool_schema(self):
        from services import tool_schemas
        names = [t["function"]["name"] for t in tool_schemas.TOOL_CALLING_TOOLS]
        assert not any("simulat" in n for n in names)


# ── finance: reserve / commit / release / idempotency ──────────────────────
@pytest.fixture
def fin_env(gen_env, monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(ig, "image_freq_state", AsyncMock(
        return_value=ig.ImageFreqDecision(applied=False, allowed=True)))
    ledger = {"reserve": [], "settle": [], "paid_consume": 0,
              "paid_release": 0}

    async def reserve(chat_id, *, source, message_id, correlation_id):
        ledger["reserve"].append((chat_id, source, message_id,
                                  correlation_id))
        return "reserve", "idem-1", "ok"

    async def settle(idem_key, chat_id, **kwargs):
        ledger["settle"].append((idem_key, chat_id, kwargs))

    async def paid_consume(*args, **kwargs):
        ledger["paid_consume"] += 1
        return True

    async def paid_release(*args, **kwargs):
        ledger["paid_release"] += 1

    monkeypatch.setattr(ig, "_reserve_or_consume", reserve)
    monkeypatch.setattr(ig, "_commit_or_release", settle)
    monkeypatch.setattr(ig, "_consume_paid_shared_budget", paid_consume)
    monkeypatch.setattr(ig, "_release_paid_shared_budget", paid_release)
    return ledger


class TestFinance:
    @pytest.mark.asyncio
    async def test_reserve_then_commit_on_delivery(self, sim_on, fin_env,
                                                   monkeypatch):
        token = _activate(width=8, height=8)
        try:
            production = await ig.produce_artifact(
                None, 1, "кот", user_id=None, db=None)
            assert production.deliverable and production.artifact is not None
            assert fin_env["reserve"]
            assert fin_env["settle"] == []      # not committed before send

            async def send(bot, chat_id, photo, reply_to_message_id=None):
                return 42

            monkeypatch.setattr("services.telegram_send.send_photo_with_id",
                                send)
            delivered = await ig.deliver_artifact(
                object(), production, db=None)
            assert delivered.ok and delivered.tg_message_id == 42
            assert len(fin_env["settle"]) == 1
            _, _, kwargs = fin_env["settle"][0]
            assert kwargs.get("delivery_failed") is False
            assert kwargs.get("generation_failed") is False
        finally:
            sim.deactivate(token)

    @pytest.mark.asyncio
    async def test_release_on_provider_failure(self, sim_on, fin_env):
        token = _activate(scenario=sim.SCENARIO_500)
        try:
            production = await ig.produce_artifact(
                None, 1, "кот", user_id=None, db=None)
            assert production.result.ok is False
            assert len(fin_env["settle"]) == 1
            _, _, kwargs = fin_env["settle"][0]
            assert kwargs.get("generation_failed") is True
            assert kwargs.get("error_code") == "http_500"
        finally:
            sim.deactivate(token)

    @pytest.mark.asyncio
    async def test_simulated_paid_shared_budget_not_charged(
            self, sim_on, gen_env, monkeypatch):
        """A simulated call never reaches the paid provider global cap."""
        budget_calls: list[str] = []

        async def consume(pg, scope, metric, amount=1):
            budget_calls.append(scope)
            return True

        async def release(pg, scope, metric):
            budget_calls.append("release:" + str(scope))

        monkeypatch.setattr("services.worker_budget.consume", consume)
        monkeypatch.setattr("services.worker_budget.release_consumption",
                            release)
        token = _activate(scenario=sim.SCENARIO_402)
        try:
            production = await ig.produce_artifact(
                None, 1, "кот", payment_entitlement=True, db=None)
            assert production.result.ok is False
            assert budget_calls == []           # no shared cap touched
        finally:
            sim.deactivate(token)

    @pytest.mark.asyncio
    async def test_real_paid_shared_budget_released_on_failure(
            self, monkeypatch):
        """Production OFF keeps consume→release for a failed paid call."""
        calls = []

        async def consume(*args, **kwargs):
            calls.append("consume")
            return True

        async def release(*args, **kwargs):
            calls.append("release")

        async def failed(prompt, **kwargs):
            return ig.GenerationResult(ok=False, reason="http_402")

        monkeypatch.setattr(ig, "_consume_paid_shared_budget", consume)
        monkeypatch.setattr(ig, "_release_paid_shared_budget", release)
        monkeypatch.setattr(ig, "generate", failed)
        production = await ig.produce_artifact(
            None, ORDINARY_CHAT, "кот", user_id=None,
            payment_entitlement=True, db=None)
        assert production.result.ok is False
        assert calls == ["consume", "release"]

    @pytest.mark.asyncio
    async def test_idempotent_replay_has_no_provider_call(self, sim_on,
                                                          fin_env, monkeypatch):
        async def reserve(chat_id, *, source, message_id, correlation_id):
            return "already_ok", "", ""

        monkeypatch.setattr(ig, "_reserve_or_consume", reserve)
        token = _activate()
        try:
            production = await ig.produce_artifact(
                None, 1, "кот", user_id=None, db=None)
            assert production.result.ok is True
            assert production.result.reason == "already"
            assert sim.calls() == []
        finally:
            sim.deactivate(token)


# ── IMG-SIM-ISOLATION-01 R1-B1: real reserve seam (no helper stubs) ─────────
@pytest.fixture
def budget_pg(monkeypatch):
    """Real `worker_budget.reserve_image` path over the existing in-memory PG
    stub (same one used by the daily-limit suite). No `_reserve_or_consume`
    stub, so `produce_artifact` exercises the actual production seam."""
    pg, state = make_pg()

    async def _limit(scope, metric):
        return 200 if scope == "global" else 60

    async def _resolve(key, *, chat_id, default):
        return 60

    async def _budgets_on(*args, **kwargs):
        return True

    monkeypatch.setattr(wb, "_metric_limit", _limit)
    monkeypatch.setattr(wb, "_resolve_limit", _resolve)
    monkeypatch.setattr(wb, "_chat_tz_name", lambda chat_id: "UTC")
    monkeypatch.setattr(budget_gate, "budgets_enabled", _budgets_on)
    wb.set_worker_budget_pg(pg)
    wb._last_purge_day = ""
    yield state
    wb.set_worker_budget_pg(None)


def _shared_key():
    return (wb.today(), "global", wb.METRIC_IMAGE_CALLS)


def _chat_key(chat_id):
    return (wb.image_day(chat_id), f"chat:{chat_id}",
            wb.METRIC_IMAGE_CALLS)


class TestReserveSeamIsolation:
    """R1-B1: the actual reserve path must be simulation-aware."""

    @pytest.fixture(autouse=True)
    def _no_freq(self, monkeypatch):
        monkeypatch.setattr(ig, "image_freq_state", AsyncMock(
            return_value=ig.ImageFreqDecision(applied=False, allowed=True)))

    @pytest.mark.asyncio
    async def test_produce_artifact_simulated_reserve_skips_global(
            self, sim_on, gen_env, budget_pg, monkeypatch, tmp_path):
        monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
        token = _activate("generate", chat_id=TEST_CHAT, width=8, height=8)
        try:
            production = await ig.produce_artifact(
                None, TEST_CHAT, "кот", user_id=None, db=None)
        finally:
            sim.deactivate(token)
        assert production.result.ok
        # The shared production cap is untouched; the test chat's own
        # accounting still reserves one call.
        assert budget_pg.budget.get(_shared_key(), 0) == 0
        assert budget_pg.budget.get(_chat_key(TEST_CHAT), 0) == 1

    @pytest.mark.asyncio
    async def test_produce_artifact_ordinary_reserve_charges_global(
            self, sim_on, gen_env, budget_pg, monkeypatch, tmp_path):
        monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
        _real_client(monkeypatch, payload=_generation_payload())
        token = _activate("generate", chat_id=TEST_CHAT, width=8, height=8)
        try:
            production = await ig.produce_artifact(
                None, ORDINARY_CHAT, "кот", user_id=None, db=None)
        finally:
            sim.deactivate(token)
        assert production.result.ok
        assert budget_pg.budget.get(_shared_key(), 0) == 1
        assert budget_pg.budget.get(_chat_key(ORDINARY_CHAT), 0) == 1

    @pytest.mark.asyncio
    async def test_produce_artifact_entitlement_simulated_skips_global(
            self, sim_on, gen_env, budget_pg, monkeypatch, tmp_path):
        from services import image_credits
        monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))

        async def reserve_credit(*args, **kwargs):
            return {"action": "reserve", "reservation_id": "ent-sim"}

        async def release_credit(*args, **kwargs):
            return None

        monkeypatch.setattr(image_credits, "reserve_credit", reserve_credit)
        monkeypatch.setattr(image_credits, "release_credit", release_credit)
        ig.set_entitlement_db(object())
        token = _activate("generate", chat_id=TEST_CHAT, width=8, height=8)
        try:
            production = await ig.produce_artifact(
                None, TEST_CHAT, "кот", user_id=555, db=None)
        finally:
            sim.deactivate(token)
            ig.set_entitlement_db(None)
        assert production.result.ok
        assert budget_pg.budget.get(_shared_key(), 0) == 0
        # Per-user consumption intentionally does not touch the per-chat
        # counter; the personal credit ledger was reserved by the real path.
        assert budget_pg.budget.get(_chat_key(TEST_CHAT), 0) == 0

    @pytest.mark.asyncio
    async def test_produce_artifact_entitlement_ordinary_charges_global(
            self, sim_on, gen_env, budget_pg, monkeypatch, tmp_path):
        from services import image_credits
        monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))

        async def reserve_credit(*args, **kwargs):
            return {"action": "reserve", "reservation_id": "ent-real"}

        async def release_credit(*args, **kwargs):
            return None

        monkeypatch.setattr(image_credits, "reserve_credit", reserve_credit)
        monkeypatch.setattr(image_credits, "release_credit", release_credit)
        _real_client(monkeypatch, payload=_generation_payload())
        ig.set_entitlement_db(object())
        token = _activate("generate", chat_id=TEST_CHAT, width=8, height=8)
        try:
            production = await ig.produce_artifact(
                None, ORDINARY_CHAT, "кот", user_id=555, db=None)
        finally:
            sim.deactivate(token)
            ig.set_entitlement_db(None)
        assert production.result.ok
        assert budget_pg.budget.get(_shared_key(), 0) == 1

    @pytest.mark.asyncio
    async def test_ordinary_reserve_release_rolls_back_global(
            self, sim_on, budget_pg):
        token = _activate("generate", chat_id=TEST_CHAT)
        key = f"{ORDINARY_CHAT}:real-release:tool"
        try:
            res = await wb.reserve_image(
                None, chat_id=ORDINARY_CHAT, idem_key=key, source="tool")
            assert res.ok and res.status == "reserved"
            assert budget_pg.budget.get(_shared_key(), 0) == 1
            await wb.release_image(None, key, error_code="real_failed")
        finally:
            sim.deactivate(token)
        assert budget_pg.budget.get(_shared_key(), 0) == 0
        assert budget_pg.budget.get(_chat_key(ORDINARY_CHAT), 0) == 0
        assert budget_pg.res[key]["status"] == "released"

    @pytest.mark.asyncio
    async def test_simulated_reserve_release_does_not_touch_global(
            self, sim_on, budget_pg):
        token = _activate("generate", chat_id=TEST_CHAT)
        key = f"{TEST_CHAT}:sim-release:tool"
        try:
            res = await wb.reserve_image(
                None, chat_id=TEST_CHAT, idem_key=key, source="tool")
            assert res.ok and res.status == "reserved"
            assert budget_pg.budget.get(_shared_key(), 0) == 0
            await wb.release_image(None, key, error_code="sim_failed")
        finally:
            sim.deactivate(token)
        # No shared row was ever created (not even a zero after rollback).
        assert _shared_key() not in budget_pg.budget
        assert budget_pg.budget.get(_chat_key(TEST_CHAT), 0) == 0


# ── review r2 blockers: B1 discovery fail-closed, B2 chat scope, B3 event ───
class TestReviewBlockers:
    @pytest.mark.asyncio
    async def test_fallback_discovery_fail_closed_no_network(
            self, sim_on, monkeypatch, no_network):
        """B1: IMAGE_FALLBACK_* + NanoGPT must not build a network client."""
        monkeypatch.setattr(Settings, "IMAGE_FALLBACK_BASE_URL",
                            "https://nano-gpt.com/api/v1")
        monkeypatch.setattr(Settings, "IMAGE_FALLBACK_MODEL",
                            "fallback-model")
        result = await me.maybe_media_fallback(
            "кот", chat_id=TEST_CHAT, primary_reason="http_500",
            operation="generate")
        assert result is None or result.ok is False
        if result is not None:
            assert result.reason == "simulation_context_lost"
        assert sim.calls() == []
        assert no_network == []

    @pytest.mark.asyncio
    async def test_edit_route_discovery_fail_closed_no_network(
            self, sim_on, no_network, tmp_path):
        """B1: NanoGPT route discovery must not build a network client."""
        cse._ROUTE_CACHE.clear()
        base = _write_png(tmp_path, "base.png", 20, 20)
        res = await cse.edit_image(
            "x", base_image_path=base, reference_paths=[],
            base_url="https://nano-gpt.com/api/v1",
            model="qwen-image-3-pro", chat_id=TEST_CHAT)
        assert res.ok is False
        assert res.reason in ("route_unverified", "simulation_context_lost")
        assert sim.calls() == []
        assert no_network == []

    @pytest.mark.asyncio
    async def test_foreign_chat_generation_uses_real_provider(
            self, sim_on, gen_env, monkeypatch):
        """IMG-SIM-ISOLATION-01: a «Тестовая» context must not block another
        chat — the ordinary chat reaches the real provider."""
        token = _activate(chat_id=TEST_CHAT)
        calls = _real_client(monkeypatch, payload=_generation_payload())
        try:
            res = await ig.generate("кот", chat_id=ORDINARY_CHAT)
        finally:
            sim.deactivate(token)
        assert res.ok and sim._image_size(res.content) == (8, 8)
        assert calls                                       # real provider used
        assert sim.calls() == []                           # no simulation

    @pytest.mark.asyncio
    async def test_matching_chat_generation_succeeds(self, sim_on, gen_env):
        token = _activate(chat_id=TEST_CHAT, width=8, height=8)
        try:
            res = await ig.generate("кот", chat_id=TEST_CHAT)
        finally:
            sim.deactivate(token)
        assert res.ok and sim._image_size(res.content) == (8, 8)

    def test_intercept_scope_classification(self, sim_on):
        token = _activate(chat_id=TEST_CHAT)
        try:
            # Test operation (matched or lost) is simulated/fail-closed.
            assert sim.intercept(sim.OPERATION_GENERATE,
                                 chat_id=TEST_CHAT) is not None
            with pytest.raises(sim.SimulationContextLost):
                sim.intercept(sim.OPERATION_GENERATE)
            # A concrete ordinary chat is never blocked.
            assert sim.intercept(sim.OPERATION_GENERATE,
                                 chat_id=ORDINARY_CHAT) is None
            assert sim.scope_state(sim.OPERATION_GENERATE,
                                   chat_id=ORDINARY_CHAT) == "real"
            assert sim.scope_state(sim.OPERATION_GENERATE,
                                   chat_id=TEST_CHAT) == "simulate"
        finally:
            sim.deactivate(token)

    def test_unscoped_context_is_rejected(self, sim_on):
        token = sim.activate(sim.SimulationContext(
            operation="generate", scenario="success", chat_id=None))
        try:
            # An unscoped trusted context cannot be matched; an unscoped or
            # canonical-test call fails closed, but a concrete ordinary chat
            # is still never blocked.
            with pytest.raises(sim.SimulationContextLost):
                sim.intercept(sim.OPERATION_GENERATE)
            assert sim.intercept(sim.OPERATION_GENERATE,
                                 chat_id=ORDINARY_CHAT) is None
            with pytest.raises(sim.SimulationContextLost):
                sim.intercept(sim.OPERATION_GENERATE, chat_id=TEST_CHAT)
        finally:
            sim.deactivate(token)

    @pytest.mark.asyncio
    async def test_foreign_chat_edit_uses_real_provider(
            self, sim_on, monkeypatch, tmp_path):
        base = _write_png(tmp_path, "base.png", 20, 20)
        token = _activate("edit", chat_id=TEST_CHAT)
        png = sim.png_bytes(16, 12, color=(9, 9, 9))
        calls = _real_client(
            monkeypatch, payload={"data": [
                {"b64_json": base64.b64encode(png).decode()}]})
        try:
            res = await cse.edit_image(
                "x", base_image_path=base, reference_paths=[],
                base_url="https://sim.invalid/v1", model="sim-model",
                chat_id=ORDINARY_CHAT)
        finally:
            sim.deactivate(token)
        assert res.ok and res.content
        assert calls
        assert sim.calls() == []


# ── IMG-SIM-ISOLATION-01: ordinary chats never blocked by a test run ───────
class TestOrdinaryChatIsolation:
    """Global flag ON must not turn a foreign test context into a user block."""

    def test_flag_on_without_context_ordinary_chat_is_real(self, sim_on):
        assert sim.scope_state(sim.OPERATION_GENERATE,
                               chat_id=ORDINARY_CHAT) == "real"
        assert sim.intercept(sim.OPERATION_GENERATE,
                             chat_id=ORDINARY_CHAT) is None

    def test_flag_on_without_context_test_chat_fails_closed(self, sim_on):
        assert sim.scope_state(sim.OPERATION_GENERATE,
                               chat_id=TEST_CHAT) == "lost"
        with pytest.raises(sim.SimulationContextLost):
            sim.intercept(sim.OPERATION_GENERATE, chat_id=TEST_CHAT)

    @pytest.mark.asyncio
    async def test_scoped_test_context_does_not_block_ordinary_generation(
            self, sim_on, gen_env, monkeypatch):
        token = _activate(chat_id=TEST_CHAT, width=8, height=8)
        calls = _real_client(monkeypatch, payload=_generation_payload())
        try:
            res = await ig.generate("кот", chat_id=ORDINARY_CHAT)
        finally:
            sim.deactivate(token)
        assert res.ok and sim._image_size(res.content) == (8, 8)
        assert calls
        assert sim.calls() == []

    @pytest.mark.asyncio
    async def test_test_chat_generation_is_simulated(self, sim_on, gen_env,
                                                     monkeypatch):
        calls = _real_client(monkeypatch, payload=_generation_payload(2, 2))
        token = _activate(chat_id=TEST_CHAT, width=8, height=8)
        try:
            res = await ig.generate("кот", chat_id=TEST_CHAT)
        finally:
            sim.deactivate(token)
        assert res.ok and sim._image_size(res.content) == (8, 8)
        assert b"TEST/SIMULATED" in res.content     # synthetic marker intact
        assert calls == []
        assert sim.calls() and sim.calls()[0].operation == "generate"

    @pytest.mark.asyncio
    async def test_ordinary_discovery_capabilities_uses_real_provider(
            self, sim_on, monkeypatch):
        seen: list[str] = []

        class _FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            async def get(self, url, params=None):
                seen.append(url)
                if "image-models" in url:
                    body = {"data": [{
                        "id": "sim-model",
                        "capabilities": {"image_generation": True,
                                         "image_to_image": True},
                        "supported_parameters": {"max_input_images": 3}}]}
                else:
                    body = {"id": "sim-model", "endpoints": [{
                        "path": "/images/edits", "method": "POST",
                        "input_reference_constraints": {"max_items": 3}}]}
                return httpx.Response(
                    200, content=json.dumps(body).encode(),
                    headers={"content-type": "application/json"},
                    request=httpx.Request("GET", url))

        monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
        token = _activate("edit", chat_id=TEST_CHAT, model="sim-model")
        try:
            adapter = me.detect_adapter("https://nano-gpt.com/api/v1")
            caps = await adapter.discover_capabilities(
                "sim-model", chat_id=ORDINARY_CHAT)
        finally:
            sim.deactivate(token)
        assert caps is not None and caps.image_edit == icap.TRUE
        assert len(seen) == 2                       # real catalog + endpoints

    @pytest.mark.asyncio
    async def test_simulated_budget_skips_global_shared_cap(self, sim_on,
                                                            monkeypatch):
        scopes: list[str] = []

        async def consume(pg, scope, metric, amount=1):
            scopes.append(scope)
            return True

        monkeypatch.setattr("services.worker_budget.consume", consume)
        token = _activate("generate", chat_id=TEST_CHAT)
        try:
            ok = await ig._consume_budget(TEST_CHAT)
        finally:
            sim.deactivate(token)
        assert ok is True
        # Chat quota still runs for the real test chat; the shared provider
        # cap is NOT charged because no paid provider call happened.
        assert scopes == [f"chat:{TEST_CHAT}"]

    @pytest.mark.asyncio
    async def test_lost_test_context_skips_global_shared_cap(self, sim_on,
                                                             monkeypatch):
        scopes: list[str] = []

        async def consume(pg, scope, metric, amount=1):
            scopes.append(scope)
            return True

        monkeypatch.setattr("services.worker_budget.consume", consume)
        # No trusted context: canonical test chat is fail-closed, and a
        # fail-closed test attempt still must not charge the shared cap.
        ok = await ig._consume_budget(TEST_CHAT)
        assert ok is True
        assert scopes == [f"chat:{TEST_CHAT}"]

    @pytest.mark.asyncio
    async def test_ordinary_budget_keeps_global_shared_cap(self, sim_on,
                                                           monkeypatch):
        scopes: list[str] = []

        async def consume(pg, scope, metric, amount=1):
            scopes.append(scope)
            return True

        monkeypatch.setattr("services.worker_budget.consume", consume)
        token = _activate("generate", chat_id=TEST_CHAT)
        try:
            ok = await ig._consume_budget(ORDINARY_CHAT)
        finally:
            sim.deactivate(token)
        assert ok is True
        assert scopes == ["global", f"chat:{ORDINARY_CHAT}"]


class TestObservability:
    def test_event_type_registered(self):
        assert "IMAGE_PROVIDER_SIMULATED" in ae.AGENTIC_EVENT_TYPES
        assert "IMAGE_PROVIDER_SIMULATED" in ae.EVENT_FIELDS

    @pytest.mark.asyncio
    async def test_event_emitted_with_safe_fields(self, sim_on, gen_env):
        """B3: the event is actually stored, with R17-safe fields only."""
        egs.reset()
        token = _activate(width=8, height=8, run_id="sim-run-1", chat_id=1)
        try:
            res = await ig.generate("кот", chat_id=1,
                                    correlation_id="sim-run-1")
        finally:
            sim.deactivate(token)
        assert res.ok
        events = egs.get_agentic_events("sim-run-1")
        matches = [e for e in events
                   if e.get("event") == "IMAGE_PROVIDER_SIMULATED"]
        assert len(matches) == 1
        ev = matches[0]
        assert ev["scenario"] == "success"
        assert ev["operation"] == "generate"
        assert str(ev["provider_call_id"]).startswith("sim_")
        assert len(str(ev["prompt_sha256"])) == 64
        assert ev["references"] == 0
        assert ev["width"] == 8 and ev["height"] == 8
        assert ev["source"] == "simulated"
        dumped = json.dumps(ev, ensure_ascii=False)
        assert "кот" not in dumped
        assert "prompt" not in ev
        assert "content" not in ev
        egs.reset()


# ── review r3 blocker B4: fail-closed discovery must not poison caches ─────
class TestCacheIsolation:
    BASE = "https://nano-gpt.com/api/v1"
    MODEL = "r3-cache-model"

    def _route_key(self):
        return cse._route_cache_key(self.BASE, self.MODEL)

    def _caps_key(self):
        return icap._cache_key("nanogpt", self.BASE, self.MODEL)

    @pytest.fixture(autouse=True)
    def _clean_caches(self, monkeypatch):
        from services import hot_config as hot
        monkeypatch.setattr(Settings, "COVER_STYLE_PROVIDER_ROUTES_ENABLED",
                            True)
        cse._ROUTE_CACHE.clear()
        icap.reset_cache()
        hot.set_config_cache(None)
        yield
        cse._ROUTE_CACHE.clear()
        icap.reset_cache()
        hot.set_config_cache(None)

    @pytest.mark.asyncio
    async def test_route_unscoped_failclosed_then_scoped_works(
            self, sim_on, no_network):
        """B4: unscoped fail-closed discovery must not cache `unverified`."""
        unscoped = await cse.resolve_edit_route(self.BASE, self.MODEL)
        assert unscoped == cse.ROUTE_UNVERIFIED
        assert self._route_key() not in cse._ROUTE_CACHE
        token = _activate("edit", chat_id=1)
        try:
            scoped = await cse.resolve_edit_route(
                self.BASE, self.MODEL, chat_id=1)
        finally:
            sim.deactivate(token)
        assert scoped == cse.ROUTE_IMAGE_EDITS
        # Simulated route metadata is synthetic test state: never cached in
        # the shared production route cache.
        assert self._route_key() not in cse._ROUTE_CACHE
        assert no_network == []

    @pytest.mark.asyncio
    async def test_simulated_route_not_reused_by_unscoped(self, sim_on,
                                                          no_network):
        token = _activate("edit", chat_id=1)
        try:
            first = await cse.resolve_edit_route(
                self.BASE, self.MODEL, chat_id=1)
        finally:
            sim.deactivate(token)
        assert first == cse.ROUTE_IMAGE_EDITS
        # No simulated route was written globally; an unscoped call without a
        # context is fail-closed (unverified), never a cached test artifact.
        again = await cse.resolve_edit_route(self.BASE, self.MODEL)
        assert again == cse.ROUTE_UNVERIFIED
        assert self._route_key() not in cse._ROUTE_CACHE
        assert no_network == []

    @pytest.mark.asyncio
    async def test_capability_unscoped_failclosed_then_scoped_works(
            self, sim_on, no_network):
        """B4: fail-closed sim auto-discovery must not cache conservative."""
        unscoped = await icap.resolve_capabilities_auto(
            "nanogpt", self.BASE, self.MODEL,
            operation=icap.OPERATION_EDIT)
        assert unscoped.image_edit == icap.UNKNOWN
        assert icap._discovery_get(self._caps_key()) is None
        token = _activate("edit", chat_id=1)
        try:
            scoped = await icap.resolve_capabilities_verified(
                "nanogpt", self.BASE, self.MODEL,
                operation=icap.OPERATION_EDIT, chat_id=1)
        finally:
            sim.deactivate(token)
        assert scoped.image_edit == icap.TRUE
        assert scoped.max_input_images == 8
        assert scoped.references_available == 7
        assert no_network == []

    @pytest.mark.asyncio
    async def test_simulated_capability_not_reused_globally(self, sim_on,
                                                            no_network):
        token = _activate("edit", chat_id=1)
        try:
            first = await icap.resolve_capabilities_verified(
                "nanogpt", self.BASE, self.MODEL,
                operation=icap.OPERATION_EDIT, chat_id=1)
        finally:
            sim.deactivate(token)
        assert first.image_edit == icap.TRUE
        # Synthetic capabilities must not enter the shared discovery cache.
        assert icap._discovery_get(self._caps_key()) is None
        # An unscoped call without a context is fail-closed (honest unknown),
        # not a cached simulated "yes".
        again = await icap.resolve_capabilities_verified(
            "nanogpt", self.BASE, self.MODEL,
            operation=icap.OPERATION_EDIT)
        assert again.image_edit == icap.UNKNOWN
        assert no_network == []

    @pytest.mark.asyncio
    async def test_direct_discover_models_failclosed(self, sim_on, no_network):
        adapter = me.NanoGPTImageAdapter(self.BASE)
        with pytest.raises(sim.SimulationContextLost):
            await adapter.discover_models()
        assert no_network == []
        token = _activate("edit", chat_id=1, model=self.MODEL)
        try:
            models = await adapter.discover_models(chat_id=1)
        finally:
            sim.deactivate(token)
        assert models and models[0]["id"] == self.MODEL
        assert no_network == []

    @pytest.mark.asyncio
    async def test_ordinary_real_discovery_is_cached_with_flag_on(
            self, sim_on, monkeypatch):
        async def fake(*args, **kwargs):
            return icap.parse_discovery({
                "id": self.MODEL,
                "capabilities": {"image_generation": True,
                                 "image_to_image": True},
                "supported_parameters": {"max_input_images": 4}})

        monkeypatch.setattr(icap, "_discover_live", fake)
        token = _activate("edit", chat_id=TEST_CHAT)
        try:
            caps = await icap.resolve_capabilities_auto(
                "nanogpt", self.BASE, self.MODEL,
                operation=icap.OPERATION_EDIT, chat_id=ORDINARY_CHAT)
        finally:
            sim.deactivate(token)
        assert caps.image_edit == icap.TRUE
        # Real provider metadata for a user chat keeps the normal cache.
        assert icap._discovery_get(self._caps_key()) is not None

    @pytest.mark.asyncio
    async def test_simulated_discovery_is_not_cached(self, sim_on,
                                                     monkeypatch):
        async def fake(*args, **kwargs):
            return icap.parse_discovery({
                "id": self.MODEL,
                "capabilities": {"image_generation": True,
                                 "image_to_image": True},
                "supported_parameters": {"max_input_images": 4}})

        monkeypatch.setattr(icap, "_discover_live", fake)
        token = _activate("edit", chat_id=TEST_CHAT)
        try:
            caps = await icap.resolve_capabilities_auto(
                "nanogpt", self.BASE, self.MODEL,
                operation=icap.OPERATION_EDIT, chat_id=TEST_CHAT)
        finally:
            sim.deactivate(token)
        assert caps.image_edit == icap.TRUE
        # Synthetic test metadata never enters the shared discovery cache.
        assert icap._discovery_get(self._caps_key()) is None

    @pytest.mark.asyncio
    async def test_sim_off_still_caches_unverified_route(self, monkeypatch):
        # Production OFF: the previous "cache honest failure" behaviour stays.
        async def _none(*args, **kwargs):
            return None

        monkeypatch.setattr(cse, "_discover_endpoints_for_route", _none)
        route = await cse.resolve_edit_route(self.BASE, self.MODEL)
        assert route == cse.ROUTE_UNVERIFIED
        assert cse._ROUTE_CACHE[self._route_key()][1] == cse.ROUTE_UNVERIFIED

    @pytest.mark.asyncio
    async def test_sim_off_still_caches_conservative_unknown(self, monkeypatch):
        async def _none(*args, **kwargs):
            return None

        monkeypatch.setattr(icap, "_discover_live", _none)
        caps = await icap.resolve_capabilities_auto(
            "nanogpt", self.BASE, self.MODEL,
            operation=icap.OPERATION_EDIT)
        assert caps.image_edit == icap.UNKNOWN
        assert icap._discovery_get(self._caps_key()) is not None
