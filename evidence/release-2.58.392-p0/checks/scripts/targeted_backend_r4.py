# -*- coding: utf-8 -*-
"""Targeted r3 checks (candidate 915f5d29a): early refusals, vision hosts,
inherited embedding/intel drafts, shared secret redaction.

Runs against the immutable archive /tmp/opencode/r3_cand_87ffba54e with
monkeypatched hot_config.get and an httpx MockTransport (no real network).
All keys are synthetic.
"""
import asyncio
import json
import os
import sys

ROOT = "/scratch/worktrees/b09e23f3a1543f6e/P0-ADMIN-RELEASE-2027-01-02-7d94947277c7-d4e7e2d0"
os.chdir(ROOT)
sys.path.insert(0, ROOT)

import httpx
from services import llm_probe as lp
from services import mca_vision as mv
import services.hot_config as hot
from services import secret_mask
from services import image_generation as ig

OUT = []
FAIL = []


def check(name, cond, detail=None):
    ok = bool(cond)
    OUT.append({"name": name, "passed": ok, "detail": detail})
    if not ok:
        FAIL.append(name)
        print("FAIL", name, json.dumps(detail, ensure_ascii=False)[:1400])
    else:
        print("ok  ", name)
    return ok


class FakeHot:
    def __init__(self, values):
        self.values = values
        self.old = None

    def __enter__(self):
        self.old = hot.get
        hot.get = lambda k, default=None: self.values.get(k, default)
        return self.values

    def __exit__(self, *a):
        hot.get = self.old


_REAL_ASYNC_CLIENT = httpx.AsyncClient
NET_CALLS = []


def _mock_handler(request):
    NET_CALLS.append({"url": str(request.url),
                      "method": request.method,
                      "auth": request.headers.get("authorization", ""),
                      "path": request.url.path})
    if request.url.path.endswith("/models"):
        return httpx.Response(200, json={"object": "list", "data": [
            {"id": "m1"}, {"id": "m2"}]})
    return httpx.Response(200, json={
        "model": "m1",
        "choices": [{"message": {"content": "ok"}}],
        "data": [{"embedding": [0.1, 0.2]}]})


class MockAsyncClient(_REAL_ASYNC_CLIENT):
    def __init__(self, *args, **kwargs):
        kwargs.pop("transport", None)
        super().__init__(transport=httpx.MockTransport(_mock_handler), **kwargs)


def run(coro):
    try:
        return asyncio.run(coro)
    except Exception as exc:
        return {"ok": True, "network_error": repr(exc)}


def fake_probe_recorder():
    calls = []

    async def fake_openai(base_url, api_key="", model="", kind="chat",
                          timeout=None, **kwargs):
        calls.append({"base_url": base_url, "api_key": api_key,
                      "model": model, "kind": kind})
        if base_url == "ftp://127.0.0.1/v1":
            return {"ok": False, "status": "not_configured",
                    "error": "base_url должен начинаться с https://",
                    "error_category": "bad_url",
                    "user_message": "Проверьте адрес сервера и путь API."}
        return {"ok": True, "status": "ok", "http_status": 200,
                "latency_ms": 1, "checked_at": "2026-12-25T00:00:00Z"}
    return calls, fake_openai


def main():
    # ── 1. Early refusals: category + human user_message, no network ──────
    _orig_client = httpx.AsyncClient
    httpx.AsyncClient = MockAsyncClient
    try:
        with FakeHot({
            "keys.llm_api_key": "",
            "keys.llm_fallback_api_key": "",
            "keys.embedding_api_key": "",
            "keys.embedding_fallback_api_key": "",
            "keys.embedding_fallback_api_key_2": "",
            "keys.intel_history_api_key": "",
            "keys.intel_bg_api_key": "",
            "keys.intel_reflection_api_key": "",
            "keys.tavily_api_key": "",
            "keys.exa_api_key": "",
            "keys.media_share_secret": "",
        }):
            mask = "\u2022" * 8 + "1111"
            NET_CALLS.clear()
            lp_cases = [
                ("probe_openai empty base",
                 lambda: lp.probe_openai("", "sk-x", "m")),
                ("probe_openai empty key",
                 lambda: lp.probe_openai("https://api.example/v1", "", "m")),
                ("probe_openai empty model",
                 lambda: lp.probe_openai("https://api.example/v1", "sk-x", "")),
                ("probe_openai mask key",
                 lambda: lp.probe_openai("https://api.example/v1", mask, "m")),
                ("probe_openai ftp url",
                 lambda: lp.probe_openai("ftp://127.0.0.1/v1", "sk-x", "m")),
                ("probe_openai relative url",
                 lambda: lp.probe_openai("old.example/v1", "sk-x", "m")),
            ]
            for name, fn in lp_cases:
                res = run(fn())
                check("early refusal " + name,
                      res.get("ok") is False
                      and isinstance(res.get("error_category"), str)
                      and bool(res.get("error_category"))
                      and isinstance(res.get("user_message"), str)
                      and bool(res.get("user_message")),
                      {k: res.get(k) for k in (
                          "ok", "error_category", "user_message", "error")})
            check("probe_openai early refusals made zero HTTP calls",
                  NET_CALLS == [], {"calls": NET_CALLS})

            NET_CALLS.clear()
            block_cases = [
                ("block draft unknown",
                 lambda: lp.probe_block("unknown_block_x", "", "", "", draft=True)),
                ("block draft direct_main empty",
                 lambda: lp.probe_block("direct_main", "", "", "", draft=True)),
                ("block draft direct_main empty model",
                 lambda: lp.probe_block("direct_main", "https://api.example/v1",
                                        "", "sk-x", draft=True)),
                ("block draft direct_main mask",
                 lambda: lp.probe_block("direct_main", "https://api.example/v1",
                                        "m", mask, draft=True)),
                ("block draft direct_main bad url",
                 lambda: lp.probe_block("direct_main", "ftp://127.0.0.1/v1",
                                        "m", "sk-x", draft=True)),
                ("block draft direct_main relative url",
                 lambda: lp.probe_block("direct_main", "old.example/v1",
                                        "m", "sk-x", draft=True)),
                ("block non-draft direct_fallback missing key",
                 lambda: lp.probe_block("direct_fallback",
                                        "https://api.example/v1", "m", "")),
                ("block non-draft direct_main empty base key model",
                 lambda: lp.probe_block("direct_main", "", "", "")),
                ("block media_share empty",
                 lambda: lp.probe_block("media_share", "", "", "")),
                ("block non-draft direct_main mask",
                 lambda: lp.probe_block("direct_main",
                                        "https://api.example/v1", "m", mask)),
                ("block media_share mask",
                 lambda: lp.probe_block("media_share", "", "", mask)),
                ("block search mask",
                 lambda: lp.probe_block("search_keys:tavily", "", "", mask)),
                ("block search bad provider",
                 lambda: lp.probe_block("search_keys:bad", "", "", "")),
                ("block search missing key",
                 lambda: lp.probe_block("search_keys", "", "", "")),
                ("block unknown non-draft",
                 lambda: lp.probe_block("unknown_block_y", "", "", "")),
            ]
            for name, fn in block_cases:
                res = run(fn())
                check("early refusal " + name,
                      res.get("ok") is False
                      and isinstance(res.get("error_category"), str)
                      and bool(res.get("error_category"))
                      and isinstance(res.get("user_message"), str)
                      and bool(res.get("user_message")),
                      {k: res.get(k) for k in (
                          "ok", "error_category", "user_message", "error")})
            check("probe_block early refusals made zero HTTP calls",
                  NET_CALLS == [], {"calls": NET_CALLS})

            NET_CALLS.clear()
            lm_cases = [
                ("models draft unknown block",
                 lambda: lp.list_models("unknown_block_z", "", "", draft=True)),
                ("models draft mask key",
                 lambda: lp.list_models("direct_main", "https://api.example/v1",
                                        mask, draft=True)),
                ("models draft bad url",
                 lambda: lp.list_models("direct_main", "ftp://127.0.0.1/v1",
                                        "sk-x", draft=True)),
                ("models draft new host no key",
                 lambda: lp.list_models("direct_main", "https://new.example/v1",
                                        "", draft=True)),
                ("models non-draft empty base",
                 lambda: lp.list_models("", "", "", draft=False)),
                ("models non-draft mask key",
                 lambda: lp.list_models("", "https://api.example/v1", mask,
                                        draft=False)),
            ]
            for name, fn in lm_cases:
                res = run(fn())
                check("early refusal " + name,
                      res.get("ok") is False
                      and isinstance(res.get("error_category"), str)
                      and bool(res.get("error_category"))
                      and isinstance(res.get("user_message"), str)
                      and bool(res.get("user_message")),
                      {k: res.get(k) for k in (
                          "ok", "error_category", "user_message", "error")})
            check("list_models early refusals made zero HTTP calls",
                  NET_CALLS == [], {"calls": NET_CALLS})

        # Revoked key flow on non-draft legacy block with saved base.
        with FakeHot({
            "models.llm_base_url": "https://api.example/v1",
            "models.llm_model_name": "m",
            "keys.llm_api_key": "",
            "keys.embedding_fallback_api_key": "",
            "keys.embedding_fallback_api_key_2": "",
            "keys.intel_history_api_key": "",
            "keys.intel_bg_api_key": "",
            "keys.intel_reflection_api_key": "",
        }):
            NET_CALLS.clear()
            res = run(lp.probe_block(
                "direct_main", "https://api.example/v1", "m", ""))
            check("revoked key legacy non-draft refuses with category",
                  res.get("ok") is False
                  and res.get("error_category") == "not_configured"
                  and "Укажите API-ключ" in res.get("user_message", "")
                  and NET_CALLS == [],
                  {k: res.get(k) for k in (
                      "ok", "error_category", "user_message", "error")}
                  | {"calls": NET_CALLS})
            NET_CALLS.clear()
            res = run(lp.list_models("direct_main", "", "", draft=False))
            check("revoked key list_models non-draft refuses with category",
                  res.get("ok") is False
                  and res.get("error_category") == "not_configured"
                  and "Укажите API-ключ" in res.get("user_message", "")
                  and NET_CALLS == [],
                  {k: res.get(k) for k in (
                      "ok", "error_category", "user_message", "error")}
                  | {"calls": NET_CALLS})
            # Revoked legacy embeddings/intel saved paths: no foreign key.
            for block in ("embeddings_fallback1", "embeddings_fallback2",
                          "intel_history_main", "intel_background_main",
                          "intel_reflection_main"):
                NET_CALLS.clear()
                res = run(lp.probe_block(block, "", "", "", draft=False))
                check("revoked key legacy %s refuses without network" % block,
                      res.get("ok") is False
                      and isinstance(res.get("error_category"), str)
                      and bool(res.get("error_category"))
                      and isinstance(res.get("user_message"), str)
                      and bool(res.get("user_message"))
                      and NET_CALLS == [],
                      {k: res.get(k) for k in (
                          "ok", "error_category", "user_message", "error")}
                      | {"calls": NET_CALLS})
    finally:
        httpx.AsyncClient = _orig_client

    # ── 2. Vision host/port binding ───────────────────────────────────────
    vision_values = {
        "models.llm_base_url": "https://main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "sk-main-1111",
        "models.vision_api_base_url": "https://vision.example/v1",
        "keys.vision_api_key": "sk-vis-2222",
        "models.vision_model": "vision-model",
        "models.vision_api_type": "openai_compatible",
    }
    with FakeHot(vision_values):
        saved = mv.resolve_route()
        check("vision saved foreign route uses vision key only",
              saved.source == "dedicated"
              and saved.base_url == "https://vision.example/v1"
              and mv.api_key_for(saved) == "sk-vis-2222",
              {"source": saved.source, "base": saved.base_url,
               "key": mv.api_key_for(saved)})
        draft_empty, inh = mv.resolve_draft_route(base_url="", model="")
        check("vision empty draft inherits main host key",
              draft_empty.base_url == "https://main.example/v1"
              and inh == "sk-main-1111"
              and mv.api_key_for(draft_empty) == "sk-main-1111",
              {"base": draft_empty.base_url, "inherited": inh,
               "key": mv.api_key_for(draft_empty)})
        draft_vis, inh_v = mv.resolve_draft_route(
            base_url="https://vision.example/v1", model="vision-model")
        check("vision draft on vision host uses vision key",
              inh_v == "sk-vis-2222"
              and mv.api_key_for(draft_vis) == "sk-vis-2222",
              {"inherited": inh_v, "key": mv.api_key_for(draft_vis)})
        draft_other, inh_o = mv.resolve_draft_route(
            base_url="https://other.example/v1", model="m")
        check("vision draft on third host gets no saved key",
              inh_o == "" and mv.api_key_for(draft_other) == "",
              {"inherited": inh_o, "key": mv.api_key_for(draft_other)})
        draft_main_path, inh_mp = mv.resolve_draft_route(
            base_url="https://main.example/v2", model="main-model")
        check("vision draft same host different path inherits main key",
              inh_mp == "sk-main-1111",
              {"inherited": inh_mp, "base": draft_main_path.base_url})
        draft_port, inh_port = mv.resolve_draft_route(
            base_url="https://main.example:8443/v1", model="main-model")
        check("vision draft different port does not inherit key",
              inh_port == "" and mv.api_key_for(draft_port) == "",
              {"inherited": inh_port, "key": mv.api_key_for(draft_port)})
        check("vision dedicated host/port comparison",
              mv._vision_endpoint_is_dedicated(
                  "http://127.0.0.1:8001/v1", "http://127.0.0.1:8000/v1")
              is True
              and mv._vision_endpoint_is_dedicated(
                  "http://127.0.0.1:8000/v2", "http://127.0.0.1:8000/v1")
              is False)

    vision_no_main_key = dict(vision_values)
    vision_no_main_key["keys.llm_api_key"] = ""
    with FakeHot(vision_no_main_key):
        saved = mv.resolve_route()
        draft_empty, inh = mv.resolve_draft_route(base_url="", model="")
        check("vision foreign key not inherited by main draft when main key empty",
              mv.api_key_for(saved) == "sk-vis-2222"
              and draft_empty.base_url == "https://main.example/v1"
              and inh == ""
              and mv.api_key_for(draft_empty) == "",
              {"saved_key": mv.api_key_for(saved),
               "draft_base": draft_empty.base_url,
               "inherited": inh,
               "draft_key": mv.api_key_for(draft_empty)})
        route_main = mv.VisionRoute(
            source="dedicated", base_url="https://main.example/v1",
            model="vision-model", api_type="openai_compatible",
            api_key_present=True, config_revision="x")
        check("vision api_key_for foreign saved key not returned for main route",
              mv.api_key_for(route_main) == "",
              {"key": mv.api_key_for(route_main)})
        route_other = mv.VisionRoute(
            source="draft", base_url="https://other.example/v1",
            model="m", api_type="openai_compatible",
            api_key_present=True, config_revision="x")
        check("vision api_key_for third host returns no key",
              mv.api_key_for(route_other) == "",
              {"key": mv.api_key_for(route_other)})

    vision_ded_no_key = dict(vision_values)
    vision_ded_no_key["keys.vision_api_key"] = ""
    with FakeHot(vision_ded_no_key):
        saved = mv.resolve_route()
        check("vision dedicated without own key does not borrow main key",
              saved.source == "dedicated"
              and saved.api_key_present is False
              and mv.api_key_for(saved) == "",
              {"source": saved.source, "present": saved.api_key_present,
               "key": mv.api_key_for(saved)})

    # ── 3. Inherited draft blocks (intel / embeddings fallback) ───────────
    calls, fake_openai = fake_probe_recorder()
    old_probe = lp.probe_openai
    lp.probe_openai = fake_openai
    try:
        main_only = {
            "models.llm_base_url": "https://main.example/v1",
            "models.llm_model_name": "main-model",
            "keys.llm_api_key": "main-key",
        }
        for block in ("intel_history_main", "intel_background_main",
                      "intel_reflection_main"):
            with FakeHot(main_only):
                calls.clear()
                res = run(lp.probe_block(block, "", "", "", draft=True))
                check("intel %s empty draft inherits main" % block,
                      res.get("ok") is True
                      and calls
                      and calls[-1] == {
                          "base_url": "https://main.example/v1",
                          "api_key": "main-key",
                          "model": "main-model",
                          "kind": "chat"},
                      {"res_ok": res.get("ok"), "calls": calls})

        intel_own = dict(main_only)
        intel_own.update({
            "models.intel_history_base_url": "https://intel.example/v1",
            "models.intel_history_model_name": "intel-model",
            "keys.intel_history_api_key": "intel-key",
        })
        with FakeHot(intel_own):
            calls.clear()
            res = run(lp.probe_block(
                "intel_history_main", "", "", "", draft=True))
            check("intel draft empty inherits main (not saved intel host)",
                  res.get("ok") is True
                  and calls[-1]["base_url"] == "https://main.example/v1"
                  and calls[-1]["api_key"] == "main-key",
                  {"calls": calls})
            calls.clear()
            res = run(lp.probe_block(
                "intel_history_main", "https://intel.example/v1",
                "intel-model", "", draft=True))
            check("intel draft on saved own host uses own key",
                  res.get("ok") is True
                  and calls[-1]["base_url"] == "https://intel.example/v1"
                  and calls[-1]["api_key"] == "intel-key",
                  {"calls": calls})
            calls.clear()
            res = run(lp.probe_block(
                "intel_history_main", "https://new.example/v1",
                "new-model", "", draft=True))
            check("intel draft new host without key -> missing_api_key no net",
                  res.get("ok") is False
                  and res.get("error_category") == "missing_api_key"
                  and calls == [],
                  {"category": res.get("error_category"),
                   "user_message": res.get("user_message"), "calls": calls})
            calls.clear()
            res = run(lp.probe_block(
                "intel_history_main", "", "", "", draft=False))
            check("intel saved non-draft uses saved own endpoint/key",
                  res.get("ok") is True
                  and calls[-1]["base_url"] == "https://intel.example/v1"
                  and calls[-1]["api_key"] == "intel-key",
                  {"calls": calls})

        emb = {
            "models.embedding_model_name": "primary-model",
            "models.embedding_base_url": "https://emb.example/v1",
            "keys.embedding_api_key": "emb-key",
            "models.embedding_fallback_base_url": "https://legacy.example/v1",
            "models.embedding_fallback_model": "legacy-model",
            "models.embedding_fallback1_base_url": "https://fb1.example/v1",
            "models.embedding_fallback1_model": "fb1-model",
            "models.embedding_fallback2_base_url": "https://fb2.example/v1",
            "models.embedding_fallback2_model": "fb2-model",
            "keys.embedding_fallback_api_key": "fb-key-1",
            "keys.embedding_fallback_api_key_2": "fb-key-2",
        }
        # Runtime expectation (llm_client.py:1774-1800): fb1 = fallback1_*
        # or legacy; fb2 = fallback2_* or fb1; keys key1/key2 respectively.
        with FakeHot(emb):
            calls.clear()
            res1 = run(lp.probe_block(
                "embeddings_fallback1", "", "", "", draft=True))
            check("embeddings_fallback1 saved draft uses fb1 endpoint/model",
                  res1.get("ok") is True and calls
                  and calls[-1]["base_url"] == "https://fb1.example/v1"
                  and calls[-1]["model"] == "fb1-model",
                  {"res_ok": res1.get("ok"), "calls": calls})
            calls.clear()
            res1n = run(lp.probe_block(
                "embeddings_fallback1", "", "", "", draft=False))
            check("embeddings_fallback1 saved non-draft uses fb1 endpoint/model",
                  res1n.get("ok") is True and calls
                  and calls[-1]["base_url"] == "https://fb1.example/v1"
                  and calls[-1]["model"] == "fb1-model",
                  {"res_ok": res1n.get("ok"), "calls": calls})
            calls.clear()
            res2 = run(lp.probe_block(
                "embeddings_fallback2", "", "", "", draft=True))
            check("embeddings_fallback2 saved draft uses fb2 endpoint/model",
                  res2.get("ok") is True and calls
                  and calls[-1]["base_url"] == "https://fb2.example/v1"
                  and calls[-1]["model"] == "fb2-model",
                  {"res": {k: res2.get(k) for k in (
                      "ok", "error_category", "user_message")},
                   "calls": calls})
            calls.clear()
            res2n = run(lp.probe_block(
                "embeddings_fallback2", "", "", "", draft=False))
            check("embeddings_fallback2 saved non-draft uses fb2 endpoint/model",
                  res2n.get("ok") is True and calls
                  and calls[-1]["base_url"] == "https://fb2.example/v1"
                  and calls[-1]["model"] == "fb2-model"
                  and calls[-1]["api_key"] == "fb-key-2",
                  {"res_ok": res2n.get("ok"), "calls": calls})
            calls.clear()
            blocked1 = run(lp.probe_block(
                "embeddings_fallback1", "https://new.example/v1", "", "",
                draft=True))
            check("embeddings_fallback1 new host no key -> missing_api_key",
                  blocked1.get("ok") is False
                  and blocked1.get("error_category") == "missing_api_key"
                  and calls == [],
                  {"category": blocked1.get("error_category"),
                   "user_message": blocked1.get("user_message"),
                   "calls": calls})
            blocked2 = run(lp.probe_block(
                "embeddings_fallback2", "https://new.example/v1", "", "",
                draft=True))
            check("embeddings_fallback2 new host no key -> missing_api_key",
                  blocked2.get("ok") is False
                  and blocked2.get("error_category") == "missing_api_key"
                  and calls == [],
                  {"category": blocked2.get("error_category"),
                   "user_message": blocked2.get("user_message"),
                   "calls": calls})
            # draft with explicit new host+key uses exactly the draft fields
            calls.clear()
            explicit = run(lp.probe_block(
                "embeddings_fallback1", "https://draft-new.example/v1",
                "draft-model", "sk-draft-7777", draft=True))
            check("embeddings_fallback1 explicit new host/key uses draft only",
                  explicit.get("ok") is True and calls
                  and calls[-1] == {
                      "base_url": "https://draft-new.example/v1",
                      "api_key": "sk-draft-7777",
                      "model": "draft-model",
                      "kind": "embeddings"},
                  {"calls": calls})

        # Fallback1 with only its own saved fields (legacy hot empty; settings
        # default still exists) must still select fb1, mirroring runtime.
        emb_fb1_only = {
            "models.embedding_model_name": "primary-model",
            "models.embedding_fallback1_base_url": "https://fb1.example/v1",
            "models.embedding_fallback1_model": "fb1-model",
            "keys.embedding_fallback_api_key": "fb-key-1",
        }
        with FakeHot(emb_fb1_only):
            calls.clear()
            res = run(lp.probe_block(
                "embeddings_fallback1", "", "", "", draft=True))
            check("embeddings_fallback1 saved-only config uses fb1 endpoint",
                  res.get("ok") is True and calls
                  and calls[-1]["base_url"] == "https://fb1.example/v1",
                  {"calls": calls})

        emb_inherit = {
            "models.embedding_model_name": "primary-model",
            "models.embedding_fallback_base_url": "https://legacy.example/v1",
            "models.embedding_fallback_model": "legacy-model",
            "keys.embedding_fallback_api_key": "legacy-key",
            "models.embedding_fallback1_base_url": "https://fb1.example/v1",
            "models.embedding_fallback1_model": "fb1-model",
            "keys.embedding_fallback_api_key_2": "key2",
            "models.embedding_fallback2_base_url": "https://fb2.example/v1",
        }
        with FakeHot(emb_inherit):
            calls.clear()
            res2 = run(lp.probe_block(
                "embeddings_fallback2", "", "", "", draft=True))
            check("embeddings_fallback2 saved draft uses saved fb2 base",
                  res2.get("ok") is True and calls
                  and calls[-1]["base_url"] == "https://fb2.example/v1",
                  {"res": {k: res2.get(k) for k in (
                      "ok", "error_category", "user_message")},
                   "calls": calls})

        # Runtime profiles from the actual LLMClient for the same config.
        from services.llm_client import LLMClient
        with FakeHot(emb):
            try:
                client = LLMClient(
                    base_url="https://emb.example/v1",
                    api_key="sk-chat-x",
                    chat_model="chat-model",
                    embed_model="primary-model",
                    embed_fallback_base_url="https://legacy.example/v1",
                    embed_fallback_api_key="fb-key-1",
                    embed_fallback_api_key_2="fb-key-2",
                    embed_fallback_model="legacy-model")
                profiles = {p["alias"]: {k: p[k] for k in (
                    "base_url", "model", "key")}
                    for p in client._embed_fallback_profiles}
            except Exception as exc:
                profiles = {"error": repr(exc)}
            check("runtime LLMClient profiles for same config use fb1/fb2",
                  profiles.get("fallback_1", {}).get("base_url")
                  == "https://fb1.example/v1"
                  and profiles.get("fallback_1", {}).get("model")
                  == "fb1-model"
                  and profiles.get("fallback_2", {}).get("base_url")
                  == "https://fb2.example/v1"
                  and profiles.get("fallback_2", {}).get("model")
                  == "fb2-model",
                  {"profiles": profiles})
    finally:
        lp.probe_openai = old_probe

    # ── 4. Shared secret redaction ────────────────────────────────────────
    secret = "MiXeD-Key-Impossible-42"
    samples = [
        "provider rejected key " + secret,
        "error key=" + secret + " end",
        "Authorization: Bearer " + secret,
        "leak " + secret.upper(),
        "api_key=" + secret.lower(),
    ]
    for i, raw in enumerate(samples):
        out = ig._redact_secret(raw, secret)
        check("image _redact_secret masks secret sample %d" % i,
              secret.lower() not in out.lower()
              and "\u2022" not in out,
              {"out": out})
    shared = secret_mask.redact_secret_text(samples[0], secret)
    check("_redact_secret delegates to shared secret_mask",
          ig._redact_secret(samples[0], secret) == ig.safe_text(shared),
          {"image": ig._redact_secret(samples[0], secret),
           "shared": shared})
    check("mask detector recognizes documented masks",
          all(secret_mask.is_secret_mask_value(x) for x in (
              "\u2022" * 8 + "1111", "\u2022" * 12,
              "abc\u2022\u2022\u2022\u2022def",
              "\u2022sk-Inside-1234\u2022\u2022\u2022\u2022"))
          and not secret_mask.is_secret_mask_value("sk-normal-1234"))

    report = {
        "candidate": "915f5d29a378f540cf2ba4b6ac5f4102e52dc05c",
        "checks": OUT,
        "failures": FAIL,
        "total": len(OUT),
        "failed": len(FAIL),
    }
    return report


if __name__ == "__main__":
    rep = main()
    out = ("/scratch/worktrees/b09e23f3a1543f6e/P0-ADMIN-RELEASE-2027-01-02-7d94947277c7-d4e7e2d0/evidence/release-2.58.392-p0/checks/targeted-backend.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=2)
    print("TOTAL", rep["total"], "FAILURES", rep["failed"])
    sys.exit(1 if rep["failed"] else 0)
