# -*- coding: utf-8 -*-
"""SYS-MODEL-LATENCY-OBSERVABILITY-01 — канонические фазы задержки моделей.

Проверяется:
  * транспортный breakdown (`llm_stats()["latency"]`): queue/request/
    retry_sleep/fallback/attempts, avg/max/counts из `_post`/fallback/stream;
  * выполнение существующего окна ответа `LLM_TIMEOUT` как предела ВСЕГО
    HTTP-ответа (медленный chunked/trickle не растягивает попытку);
  * fallback-логи/метрики и фактическая атрибуция fallback provider/model
    в Summary supervisor (раньше приписывалось primary), точные attempts,
    раздельные primary_ms/fallback_ms/request_ms/retry_sleep_ms и обучение
    adaptive-оценщика по успешной ноге, а не по сумме timeout+fallback;
  * mca_events.metrics.providers различает text/image, не смешивает
    progress/start-события и отдаёт breakdown фаз из usage_json;
  * runtime_probes llm.telemetry отдаёт live transport breakdown;
  * конкурентная нагрузка: общий клиент/пул, смешанные retry/fallback,
    счётчики и максимальные значения остаются согласованными.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time

import httpx
import pytest

import services.llm_client as lc
from services import hot_config as hot
from services import mca_events as me
from services import summary_llm_supervisor as sup
from services.llm_client import LLMClient, LLMTimeoutError, llm_stats, reset_llm_stats


class _Cache:
    def __init__(self, data=None):
        self.data = dict(data or {})

    def get(self, key, default=None):
        return self.data.get(key, default)

    async def set(self, key, value, category=None):
        self.data[key] = value


@pytest.fixture
def hot_cache(monkeypatch):
    old = hot.get_config_cache()
    cache = _Cache()
    hot.set_config_cache(cache)
    try:
        yield cache
    finally:
        hot.set_config_cache(old)


@pytest.fixture(autouse=True)
def _clean_stats(monkeypatch):
    reset_llm_stats()
    sup.reset_telemetry()
    yield
    reset_llm_stats()
    sup.reset_telemetry()


class _NoopAnalytics:
    async def _noop(self, *args, **kwargs):
        return None


def _client(*, fallback=False, max_retries=0, timeout=5.0):
    client = LLMClient(
        base_url="https://primary.example/v1", api_key="k-primary",
        chat_model="primary-model", embed_model="embed-model",
        timeout=timeout, max_retries=max_retries,
        fallback_base_url="https://fallback.example/v1" if fallback else "",
        fallback_model="fallback-model" if fallback else "",
        fallback_api_key="k-fb" if fallback else "",
    )
    client._record_global_usage = _NoopAnalytics()._noop
    client._record_analytics = _NoopAnalytics()._noop
    return client


def _patch_async_post(monkeypatch, handler):
    async def _post(self, url, *, json=None, timeout=None, **kwargs):
        result = handler(url, json, timeout, kwargs)
        if asyncio.iscoroutine(result):
            result = await result
        if isinstance(result, BaseException):
            raise result
        return result

    monkeypatch.setattr(httpx.AsyncClient, "post", _post)


def _ok_payload(content="ok"):
    return {"choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2}}


class _FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status
        self.headers = httpx.Headers()
        self.content = json.dumps(payload).encode()
        self.text = self.content.decode("utf-8", "replace")

    def json(self):
        return self._payload


# ── 1. Транспортный breakdown + retry/backoff/queue/attempts ───────────────

@pytest.mark.asyncio
async def test_transport_breakdown_records_retries_and_phases(
        hot_cache, monkeypatch, caplog):
    hot_cache.data.update({
        "models.llm_retry_backoff_base": 0.01,
        "models.llm_retry_backoff_cap": 0.01,
        "models.llm_retry_jitter_max": 0.0,
        "models.llm_timeout": 5.0,
        "models.llm_total_budget": 5.0,
        "models.llm_max_retries": 2,
    })
    calls = {"n": 0}

    async def handler(url, payload, timeout, kw):
        calls["n"] += 1
        if calls["n"] < 3:
            return _FakeResponse({"error": "rate"}, status=429)
        await asyncio.sleep(0.02)
        return _FakeResponse(_ok_payload("done"))

    _patch_async_post(monkeypatch, handler)
    client = _client(max_retries=2)
    with caplog.at_level(logging.INFO, logger=lc.__name__):
        text = await client.generate([{"role": "user", "content": "hi"}],
                                     module="test", step="phase")
    assert text == "done"
    assert calls["n"] == 3
    lat = llm_stats()["latency"]
    assert lat["counters"]["logical_calls"] == 1
    assert lat["counters"]["transport_calls"] == 1
    assert lat["counters"]["attempts"] == 3
    assert lat["counters"]["retries"] == 2
    assert lat["samples"]["request_ms"]["count"] == 3
    assert lat["samples"]["request_ms"]["max_ms"] >= 20.0
    assert lat["samples"]["retry_sleep_ms"]["count"] == 2
    assert lat["samples"]["retry_sleep_ms"]["total_ms"] >= 20.0
    assert lat["samples"]["queue_ms"]["count"] == 1
    assert lat["samples"]["transport_total_ms"]["count"] == 1
    assert lat["samples"]["logical_total_ms"]["count"] == 1
    assert lat["sync_request_includes_server_generation"] is True
    logged = "\n".join(r.getMessage() for r in caplog.records
                       if "LLM request OK" in r.getMessage())
    assert "retry_sleep_ms=" in logged and "request_ms=" in logged
    assert "total_ms=" in logged
    await client.close()


# ── 2. Существующее окно LLM_TIMEOUT ограничивает ВЕСЬ HTTP-ответ ──────────

@pytest.mark.asyncio
async def test_slow_trickle_response_is_bounded_by_configured_window(
        hot_cache, monkeypatch):
    hot_cache.data.update({
        "models.llm_timeout": 0.08,
        "models.llm_total_budget": 5.0,
        "models.llm_max_retries": 0,
    })
    saw_timeout = {"value": None}

    async def slow_post(self, url, *, json=None, timeout=None, **kw):
        await asyncio.sleep(4.0)
        return _FakeResponse(_ok_payload())

    monkeypatch.setattr(httpx.AsyncClient, "post", slow_post)
    client = _client(timeout=0.08, max_retries=0)
    started = time.monotonic()
    with pytest.raises(LLMTimeoutError) as raised:
        await client.generate([{"role": "user", "content": "hi"}])
    elapsed = time.monotonic() - started
    assert elapsed < 1.5, elapsed
    assert raised.value.cause_class == "ReadTimeout"
    stats = llm_stats()
    assert stats["read_timeouts"] == 1
    assert stats["timeouts"] == 1
    assert stats["latency"]["counters"]["attempts"] == 1
    await client.close()


# ── 3. Fallback attempt: лог/метрика/время, успешный fallback ──────────────

@pytest.mark.asyncio
async def test_primary_failure_then_fallback_records_fallback_attempt(
        hot_cache, monkeypatch, caplog):
    hot_cache.data.update({
        "models.llm_timeout": 5.0,
        "models.llm_total_budget": 5.0,
        "models.llm_max_retries": 0,
        "models.llm_fallback_timeout_seconds": 5.0,
        "models.llm_fallback_max_retries": 0,
    })
    order = []

    async def handler(url, payload, timeout, kw):
        order.append(url)
        if "primary.example" in url:
            return _FakeResponse({"error": "down"}, status=502)
        await asyncio.sleep(0.02)
        return _FakeResponse(_ok_payload("from-fallback"))

    _patch_async_post(monkeypatch, handler)
    client = _client(fallback=True, max_retries=0)
    with caplog.at_level(logging.INFO, logger=lc.__name__):
        text = await client.generate([{"role": "user", "content": "hi"}])
    assert text == "from-fallback"
    assert len(order) == 2
    lat = llm_stats()["latency"]
    assert lat["counters"]["fallback_calls"] == 1
    assert lat["counters"]["fallback_legs"] == 1
    assert lat["counters"]["fallback_attempts"] == 1
    assert lat["counters"]["fallback_successes"] == 1
    assert lat["samples"]["fallback_ms"]["count"] == 1
    assert lat["samples"]["fallback_ms"]["max_ms"] >= 20.0
    logs = "\n".join(r.getMessage() for r in caplog.records)
    assert "LLM fallback request OK" in logs
    assert "provider=fallback.example" in logs
    assert "model=fallback-model" in logs
    assert "key" not in logs.replace("fallback_model", "")
    await client.close()


# ── 4. Summary supervisor: fallback attribution + честный breakdown ────────

def _patch_replan(monkeypatch):
    from services import model_capacity as mc

    async def fake_replan(*, base_url="", model="", required_input_tokens=0,
                          reserved_output_tokens=0, current_mode="",
                          segment_artifacts_created=False):
        return mc.SummaryCapacityPlan(
            mode=mc.MODE_WHOLE_WINDOW, reason="fits_effective_context",
            provider="test", model=model,
            effective_context_window=131072,
            required_input_tokens=required_input_tokens,
            reserved_output_tokens=reserved_output_tokens,
            safety_margin_tokens=(131072 - required_input_tokens
                                  - reserved_output_tokens),
            window_source="runtime", confidence="estimated",
            fallback_used=False)

    monkeypatch.setattr(mc, "replan_summary_capacity", fake_replan)


def _capture_events(monkeypatch):
    captured = []

    def fake_emit(event_name, **kwargs):
        captured.append((event_name, kwargs))

    from services import pipeline_events
    monkeypatch.setattr(pipeline_events, "_emit", fake_emit)
    return captured


def _profiles():
    from services.model_slots import TextModelProfile
    return (
        TextModelProfile("primary.profile", "https://primary.example/v1",
                         "primary-model", "k-primary", "answers"),
        TextModelProfile("fallback.profile", "https://fallback.example/v1",
                         "fallback-model", "k-fb", "answers"),
    )


@pytest.mark.asyncio
async def test_supervisor_fallback_records_actual_provider_and_breakdown(
        hot_cache, monkeypatch):
    hot_cache.data.update({
        "models.llm_timeout": 5.0,
        "models.llm_total_budget": 5.0,
        "models.llm_max_retries": 0,
        "models.llm_retry_backoff_base": 0.0,
    })
    _patch_replan(monkeypatch)
    captured = _capture_events(monkeypatch)
    calls = {"primary": 0, "fallback": 0}

    async def handler(url, payload, timeout, kw):
        if "primary.example" in url:
            calls["primary"] += 1
            return _FakeResponse({"error": "overflow"}, status=402)
        calls["fallback"] += 1
        await asyncio.sleep(0.03)
        return _FakeResponse(_ok_payload("fallback text"))

    _patch_async_post(monkeypatch, handler)
    llm = _client(max_retries=0)
    content, usage = await sup.execute_supervised(
        llm, messages=[{"role": "user", "content": "x"}],
        operation="writer", correlation_id="run-fb", chat_id=None,
        module="summary", step="l2_writer", profiles=_profiles())
    assert content == "fallback text"
    assert calls == {"primary": 1, "fallback": 1}
    success = [(n, k) for n, k in captured
               if n == "SUMMARY_WRITER_ACTIVITY"
               and k.get("outcome") == "success"]
    failed = [(n, k) for n, k in captured
              if n == "SUMMARY_WRITER_ACTIVITY"
              and k.get("outcome") == "failed"]
    assert failed, captured
    assert failed[0][1].get("counts", {}).get("http_attempts") == 1
    assert success, captured
    kw = success[-1][1]
    counts = kw.get("counts") or {}
    assert kw.get("provider") == "fallback.example"
    assert kw.get("model") == "fallback-model"
    assert counts["http_attempts"] == 2
    assert counts.get("fallback") is True
    assert counts.get("fallback_ms", 0) >= 20
    assert counts.get("primary_ms", 0) >= 0
    assert counts.get("request_ms", 0) >= 20
    assert "primary_provider" in counts
    state = sup.recent_states()[-1]
    assert state["model"] == "fallback-model"
    assert state["http_attempts"] == 2
    await llm.close()


@pytest.mark.asyncio
async def test_supervisor_retry_attempts_exact_and_estimator_learns_leg_only(
        hot_cache, monkeypatch):
    hot_cache.data.update({
        "models.llm_timeout": 5.0,
        "models.llm_total_budget": 5.0,
        "models.llm_max_retries": 0,
        "models.llm_retry_backoff_base": 0.0,
    })
    _patch_replan(monkeypatch)
    captured = _capture_events(monkeypatch)
    calls = {"n": 0}

    async def handler(url, payload, timeout, kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("flap")
        await asyncio.sleep(0.01)
        return _FakeResponse(_ok_payload("second attempt"))

    _patch_async_post(monkeypatch, handler)
    llm = _client(max_retries=0)
    content, _ = await sup.execute_supervised(
        llm, messages=[{"role": "user", "content": "x"}],
        operation="l1", correlation_id="run-retry", chat_id=None,
        module="summary", step="l1_clusterizer",
        profiles=_profiles())
    assert content == "second attempt"
    success = [(n, k) for n, k in captured
               if n == "SUMMARY_L1_ACTIVITY"
               and k.get("outcome") == "success"]
    assert success
    counts = success[-1][1].get("counts") or {}
    assert counts["http_attempts"] == 2
    assert counts["retries"] == 1
    assert "request_ms" in counts and "retry_sleep_ms" in counts
    snap = sup.telemetry_snapshot()
    entry = next(v for k, v in snap.items() if "|l1|" in k)
    assert entry["samples"] == 1
    # успешная нога — короткая (не включает попытку-ошибку фантомно)
    assert entry["p50_s"] < 1.0
    await llm.close()


# ── 5. mca_events.metrics: providers only terminal + text/image distinction ─

@pytest.mark.asyncio
async def test_metrics_providers_breakdown_excludes_progress_and_images(
        tmp_path):
    from services.database import DatabaseService

    db = DatabaseService(str(tmp_path / "m.db"))
    await db.initialize()
    try:
        me.emit_mca_event(
            "COVER_STYLE_RUNNING", outcome="pending_external",
            component="cover", provider="nano-gpt.com",
            model="qwen-image", duration_ms=60000)
        me.emit_mca_event(
            "COVER_STYLE_SUCCEEDED", outcome=me.OUTCOME_SUCCESS,
            component="cover", provider="nano-gpt.com",
            model="qwen-image", duration_ms=150000)
        me.emit_mca_event(
            "SUMMARY_L1_ACTIVITY", outcome=me.OUTCOME_SUCCESS,
            component="summary", provider="nano-gpt.com", model="text-a",
            duration_ms=1000,
            usage_json={"http_attempts": 1, "queue_ms": 10,
                        "request_ms": 900, "fallback": False})
        me.emit_mca_event(
            "SUMMARY_WRITER_ACTIVITY", outcome=me.OUTCOME_FAILED,
            level=me.LEVEL_ERROR, component="summary",
            provider="openrouter.ai", model="text-b", duration_ms=500,
            reason_code="provider_unavailable",
            usage_json={"http_attempts": 2, "retry_sleep_ms": 50,
                        "request_ms": 400, "fallback": True,
                        "primary_ms": 200, "fallback_ms": 300,
                        "queue_ms": 5})
        assert await me.flush_events(db) == 4
        m = await me.metrics(db)
        p = m["metrics"]["providers"]
        assert p["available"] is True
        # headline — только text-модель (не image и не progress)
        assert p["requests"] == 2
        assert p["errors"] == 1
        assert p["latency_avg_ms"] == 750.0
        assert p["latency_max_ms"] == 1000
        assert p["request_latency_avg_ms"] == 650.0
        assert p["request_latency_max_ms"] == 900.0
        assert p["image"]["requests"] == 1
        assert p["image"]["latency_avg_ms"] == 150000.0
        assert "COVER_STYLE_RUNNING" not in p["by_event"]
        assert p["by_event"]["SUMMARY_L1_ACTIVITY"]["category"] == "text"
        assert p["by_event"]["COVER_STYLE_SUCCEEDED"]["category"] == "image"
        bd = p["breakdown"]
        assert bd["events_with_usage"] == 2
        assert bd["attempts_total"] == 3
        assert bd["attempts_max"] == 2
        assert bd["retries_total"] == 0
        assert bd["fallback_requests"] == 1
        phases = bd["phases"]
        assert phases["queue_ms"]["avg_ms"] == 7.5
        assert phases["queue_ms"]["max_ms"] == 10.0
        assert phases["request_ms"]["count"] == 2
        assert phases["retry_sleep_ms"]["max_ms"] == 50.0
        assert phases["fallback_ms"]["max_ms"] == 300.0
        assert phases["primary_ms"]["max_ms"] == 200.0
    finally:
        await db.close()


# ── 6. runtime_probes llm.telemetry: live transport breakdown ──────────────

@pytest.mark.asyncio
async def test_llm_probe_exposes_live_transport_breakdown(tmp_path,
                                                         monkeypatch):
    from services.database import DatabaseService
    from services import runtime_probes as rp

    db = DatabaseService(str(tmp_path / "probe.db"))
    await db.initialize()
    try:
        me.emit_mca_event(
            "SUMMARY_L1_ACTIVITY", outcome=me.OUTCOME_SUCCESS,
            component="summary", provider="nano-gpt.com", model="m",
            duration_ms=100, usage_json={"http_attempts": 1,
                                         "queue_ms": 2, "request_ms": 90})
        assert await me.flush_events(db) == 1
        # Прогоняем один реальный транспортный вызов для live-счётчиков.
        async def handler(url, payload, timeout, kw):
            await asyncio.sleep(0.01)
            return _FakeResponse(_ok_payload())

        _patch_async_post(monkeypatch, handler)
        client = _client(max_retries=0)
        await client.generate([{"role": "user", "content": "hi"}])
        obs = await rp._probe_llm_telemetry(
            rp.ProbeContext(deps=rp.ProbeDeps(db=db),
                            limits=rp.ProbeLimits(), chat_id=None,
                            scope=rp.READ_SCOPE_INSTANCE,
                            request_id="r"))
        facts = obs.facts
        assert "providers" in facts["groups"]
        assert facts["groups"]["providers"]["requests"] == 1
        assert "breakdown" in facts["groups"]["providers"]
        assert facts["transport"]["requests"] == 1
        assert facts["transport"]["latency"]["counters"]["transport_calls"] == 1
        assert facts["transport"]["latency"]["samples"]["request_ms"]["count"] == 1
        blob = json.dumps(facts, ensure_ascii=False)
        assert "k-primary" not in blob and "hi" not in blob
        await client.close()
    finally:
        await db.close()


# ── 7. Конкурентная нагрузка: общий клиент, retry/fallback, счётчики ───────

@pytest.mark.asyncio
async def test_concurrent_calls_keep_breakdown_consistent(hot_cache,
                                                          monkeypatch):
    hot_cache.data.update({
        "models.llm_timeout": 5.0,
        "models.llm_total_budget": 5.0,
        "models.llm_max_retries": 1,
        "models.llm_retry_backoff_base": 0.005,
        "models.llm_retry_backoff_cap": 0.005,
        "models.llm_retry_jitter_max": 0.0,
        "models.llm_fallback_timeout_seconds": 5.0,
        "models.llm_fallback_max_retries": 0,
    })
    lock = asyncio.Lock()
    seen = {"primary": 0, "fallback": 0}

    async def handler(url, payload, timeout, kw):
        text = str(((payload or {}).get("messages") or [{}])[0].get("content", ""))
        async with lock:
            if "primary.example" in url:
                seen["primary"] += 1
                n = seen["primary"]
            else:
                seen["fallback"] += 1
                n = 0
        await asyncio.sleep(0.015)
        if "primary.example" in url and text == "fb":
            return _FakeResponse({"error": "down"}, status=502)
        if "primary.example" in url and text.startswith("retry") and n % 2 == 1:
            return _FakeResponse({"error": "busy"}, status=429)
        return _FakeResponse(_ok_payload("ok"))

    _patch_async_post(monkeypatch, handler)
    client = _client(fallback=True, max_retries=2)
    tasks = []
    for i in range(18):
        content = "fb" if i < 3 else (f"retry{i}" if i < 6 else f"m{i}")
        tasks.append(client.generate(
            [{"role": "user", "content": content}],
            module="load", step="concurrent"))
    started = time.monotonic()
    results = await asyncio.gather(*tasks)
    elapsed = time.monotonic() - started
    assert results == ["ok"] * 18
    assert elapsed < 2.0   # параллельно, не последовательно
    lat = llm_stats()["latency"]
    assert lat["counters"]["logical_calls"] == 18
    assert lat["counters"]["transport_calls"] >= 18
    assert lat["samples"]["logical_total_ms"]["count"] == 18
    assert lat["samples"]["logical_total_ms"]["max_ms"] < 1000.0
    assert lat["counters"]["fallback_attempts"] >= 1
    assert lat["counters"]["fallback_successes"] >= 1
    assert lat["counters"]["retries"] >= 1
    assert lat["samples"]["request_ms"]["count"] == lat["counters"]["attempts"]
    await client.close()


# ── 8. Streaming breakdown: network / ttfa / generation ────────────────────

@pytest.mark.asyncio
async def test_stream_breakdown_splits_network_ttfa_generation(monkeypatch):
    class _StreamResp:
        status_code = 200

        async def aiter_lines(self):
            await asyncio.sleep(0.01)
            yield 'data: ' + json.dumps({"choices": [{"delta": {"content": "A"}}]})
            await asyncio.sleep(0.02)
            yield 'data: ' + json.dumps({"choices": [{"delta": {"content": "B"}}]})
            yield "data: [DONE]"

    class _StreamCtx:
        async def __aenter__(self):
            return _StreamResp()

        async def __aexit__(self, *exc):
            return False

    class _FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        def stream(self, method, url, *, json=None, headers=None):
            self.payload = json
            return _StreamCtx()

    monkeypatch.setattr(lc.httpx, "AsyncClient", _FakeClient)
    client = _client()
    content, usage = await client.stream_chat_completion(
        [{"role": "user", "content": "x"}], api_key="k",
        base_url="https://primary.example/v1", timeout=5.0)
    assert content == "AB"
    lat = llm_stats()["latency"]
    assert lat["counters"]["streaming_calls"] == 1
    assert lat["samples"]["network_ms"]["count"] == 1
    assert lat["samples"]["ttfa_ms"]["count"] == 1
    assert lat["samples"]["generation_ms"]["count"] == 1
    assert lat["samples"]["network_ms"]["avg_ms"] >= 0
    assert lat["samples"]["ttfa_ms"]["avg_ms"] >= 5.0
    assert lat["samples"]["generation_ms"]["avg_ms"] >= 10.0
    assert lat["samples"]["request_ms"]["avg_ms"] >= 20.0
    await client.close()


# ── 9. Конкурентный Supervisor под нагрузкой (изоляция событий/метрик) ─────

@pytest.mark.asyncio
async def test_supervisor_concurrent_load_isolated_breakdown(hot_cache,
                                                             monkeypatch):
    hot_cache.data.update({
        "models.llm_timeout": 5.0,
        "models.llm_total_budget": 5.0,
        "models.llm_max_retries": 0,
        "models.llm_retry_backoff_base": 0.0,
    })
    _patch_replan(monkeypatch)
    captured = _capture_events(monkeypatch)

    async def handler(url, payload, timeout, kw):
        text = str(((payload or {}).get("messages") or [{}])[0].get("content", ""))
        await asyncio.sleep(0.02)
        if "primary.example" in url and "fb" in text:
            return _FakeResponse({"error": "down"}, status=502)
        return _FakeResponse(_ok_payload("ok"))

    _patch_async_post(monkeypatch, handler)
    llm = _client(max_retries=0)
    tasks = [
        sup.execute_supervised(
            llm, messages=[{"role": "user", "content": f"q{i}" + (" fb" if i % 3 == 0 else "")}],
            operation="writer", correlation_id=f"run-{i}", chat_id=None,
            module="summary", step="l2_writer", profiles=_profiles())
        for i in range(9)
    ]
    started = time.monotonic()
    results = await asyncio.gather(*tasks)
    assert len(results) == 9
    assert time.monotonic() - started < 1.5
    success = [(n, k) for n, k in captured
               if n == "SUMMARY_WRITER_ACTIVITY"
               and k.get("outcome") == "success"]
    assert len(success) == 9
    assert all(isinstance(k.get("counts"), dict) for _, k in success)
    fallback_success = [k for _, k in success
                        if (k.get("counts") or {}).get("fallback")]
    assert len(fallback_success) == 3
    for k in fallback_success:
        assert k.get("provider") == "fallback.example"
        assert k.get("model") == "fallback-model"
    for _, k in success:
        assert "queue_ms" in (k.get("counts") or {})
        assert "request_ms" in (k.get("counts") or {})
    lat = llm_stats()["latency"]
    assert lat["counters"]["fallback_legs"] >= 3
    assert lat["samples"]["logical_total_ms"]["count"] >= 9
    await llm.close()
