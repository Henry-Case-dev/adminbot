# -*- coding: utf-8 -*-
"""Independent r4 checks for P0-1 (candidate 915f5d29a).

Covers:
  * embeddings fallback1/2 saved/draft endpoint+model priority and key host binding;
  * saved-only fallback1 without legacy does not go to default/primary endpoint;
  * fallback2 never receives fallback1 key and vice versa;
  * cascade endpoint move via fallback1 requires new/revoked fallback2 key (422),
    and new key / revoke allows save;
  * runtime profile and /api/llm/models draft behavior;
  * HTTP save guard + secret/mask non-leak in responses/logs, provider echo redaction.

Uses real FastAPI create_app + fake PG/ConfigCache (tests/test_webapp_api.py helpers)
and local fake provider (patched probe_openai / httpx.MockTransport). No real network,
no production, synthetic secrets only.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import types
import urllib.parse

ROOT = "/scratch/worktrees/b09e23f3a1543f6e/P0-ADMIN-RELEASE-2027-01-02-7d94947277c7-d4e7e2d0"
os.chdir(ROOT)
sys.path.insert(0, ROOT)

import httpx
from fastapi.testclient import TestClient

from services.config_cache import ConfigCache
from services.prompt_release_policy import MemoryPromptJournal
from services import prompt_release_policy as prompt_release_policy
from services import provider_routing as pr
from services import llm_probe as lp
from services import hot_config as hot
from services import embedding_control_plane as ecp
from services.llm_client import LLMClient
from web.app import create_app
from web.api import routes as routes_mod
from web.api import deps as deps_mod
import services.info_service as info_service
from tests import test_webapp_api as twa

OUT = []
FAIL = []


def check(name, cond, detail=None):
    ok = bool(cond)
    OUT.append({"name": name, "passed": ok, "detail": detail})
    if not ok:
        FAIL.append(name)
        print("FAIL", name, json.dumps(detail, ensure_ascii=False)[:1800])
    else:
        print("ok  ", name)
    return ok


def make_client(initial_values=None):
    """Create real FastAPI app with in-memory fake PG/ConfigCache."""
    conn = twa._FakeConn(
        settings_rows=[
            {"key": "models.llm_timeout", "value": 30.0, "category": "models",
             "updated_at": None},
            {"key": "limits.search_max_symbols", "value": 8000,
             "category": "limits", "updated_at": None},
        ],
        role_rows=[
            {"role_name": "admin", "permissions": {"wildcard": True},
             "is_custom": False},
            {"role_name": "user", "permissions": {}, "is_custom": False},
        ],
        admin_rows=[
            {"telegram_id": twa.ADMIN_ID, "role_name": "admin",
             "added_by": None, "created_at": "2026-08-30T00:00:00+00:00"},
        ],
    )
    # seed synthetic saved values directly in the fake settings table
    for k, v in (initial_values or {}).items():
        cat = k.split(".", 1)[0]
        conn._settings_rows.append(
            {"key": k, "value": v, "category": cat, "updated_at": None})
    cache = ConfigCache(pg=twa._FakePg(conn), retry_attempts=1, retry_delay=0)
    journal = MemoryPromptJournal()
    patched = [
        (deps_mod, "settings", types.SimpleNamespace(API_TOKEN=twa.TEST_TOKEN)),
        (info_service, "settings", types.SimpleNamespace(
            INFO_TEXT_FILE="/tmp/opencode/tmp-r4/info_text.md",
            ADMIN_USER_ID=twa.ADMIN_ID)),
        (routes_mod, "_prompt_journal", lambda cache_: journal),
        (prompt_release_policy, "default_journal", lambda cache_: journal),
    ]
    old = []
    for mod, attr, val in patched:
        old.append((mod, attr, getattr(mod, attr)))
        setattr(mod, attr, val)
    app = create_app(cache)
    tc = TestClient(app)
    tc.__enter__()
    tc.cache = cache
    tc.journal = journal
    return tc, cache, conn, old


def close_client(tc, old):
    try:
        tc.__exit__(None, None, None)
    finally:
        for mod, attr, val in reversed(old):
            setattr(mod, attr, val)


def save(tc, values):
    return tc.post("/api/config", headers=twa._hdr(twa.ADMIN_ID), json={
        "items": [{"key": k, "value": v} for k, v in values.items()]})


def main():
    old_probe = lp.probe_openai
    old_hot_cache = hot._cache
    old_async_client = httpx.AsyncClient
    try:
        # ── 1. Full config: priority + host binding + runtime profiles ─────
        tc, cache, conn, old = make_client()
        try:
            routes_mod.reset_llm_test_rate_limit()
            hot._cache = cache
            initial = {
                "models.embedding_model_name": "primary-embed-model",
                "models.embedding_base_url": "https://primary-embed.example/v1",
                "keys.embedding_api_key": "primary-embed-key",
                "models.embedding_fallback_base_url": "https://legacy.example/v1",
                "models.embedding_fallback_model": "legacy-model",
                "models.embedding_fallback1_base_url": "https://fb1.example/v1",
                "models.embedding_fallback1_model": "fb1-model",
                "models.embedding_fallback2_base_url": "https://fb2.example/v1",
                "models.embedding_fallback2_model": "fb2-model",
                "keys.embedding_fallback_api_key": "fb1-secret-1111",
                "keys.embedding_fallback_api_key_2": "fb2-secret-2222",
            }
            r = save(tc, initial)
            check("initial embedding config save returns 200", r.status_code == 200,
                  {"status": r.status_code, "text": r.text[:400]})

            calls = []

            async def fake_openai(base_url, api_key="", model="", kind="chat",
                                  timeout=None, **kwargs):
                calls.append({"base_url": base_url, "api_key": api_key,
                              "model": model, "kind": kind})
                return {"ok": True, "status": "ok", "http_status": 200,
                        "latency_ms": 1, "checked_at": "2026-12-25T00:00:00Z"}

            lp.probe_openai = fake_openai

            def route_test(block, **extra):
                routes_mod.reset_llm_test_rate_limit()
                return tc.post("/api/llm/test", headers=twa._hdr(twa.ADMIN_ID),
                               json={"block": block, **extra}).json()

            # saved draft/non-draft fb1/fb2 — own endpoint/model/key
            calls.clear()
            res = route_test("embeddings_fallback1", draft=True)
            check("saved draft fb1 uses fb1 endpoint/model/key",
                  res.get("ok") is True and calls == [{
                      "base_url": "https://fb1.example/v1",
                      "api_key": "fb1-secret-1111",
                      "model": "fb1-model", "kind": "embeddings"}],
                  {"res": res, "calls": calls})

            calls.clear()
            res = asyncio.run(lp.probe_block("embeddings_fallback1", "", "",
                                             "", draft=False))
            check("saved non-draft fb1 uses fb1 endpoint/model/key",
                  res.get("ok") is True and calls == [{
                      "base_url": "https://fb1.example/v1",
                      "api_key": "fb1-secret-1111",
                      "model": "fb1-model", "kind": "embeddings"}],
                  {"res": res, "calls": calls})

            calls.clear()
            res = route_test("embeddings_fallback2", draft=True)
            check("saved draft fb2 uses fb2 endpoint/model/key",
                  res.get("ok") is True and calls == [{
                      "base_url": "https://fb2.example/v1",
                      "api_key": "fb2-secret-2222",
                      "model": "fb2-model", "kind": "embeddings"}],
                  {"res": res, "calls": calls})

            calls.clear()
            res = asyncio.run(lp.probe_block("embeddings_fallback2", "", "",
                                             "", draft=False))
            check("saved non-draft fb2 uses fb2 endpoint/model/key",
                  res.get("ok") is True and calls == [{
                      "base_url": "https://fb2.example/v1",
                      "api_key": "fb2-secret-2222",
                      "model": "fb2-model", "kind": "embeddings"}],
                  {"res": res, "calls": calls})

            # draft model override keeps saved base/key
            calls.clear()
            res = route_test("embeddings_fallback1", draft=True,
                             model="override-model")
            check("draft fb1 model override keeps fb1 base/key",
                  res.get("ok") is True and calls == [{
                      "base_url": "https://fb1.example/v1",
                      "api_key": "fb1-secret-1111",
                      "model": "override-model", "kind": "embeddings"}],
                  {"res": res, "calls": calls})

            # same host different path still receives saved key
            calls.clear()
            res = route_test("embeddings_fallback1", draft=True,
                             base_url="https://fb1.example/v2")
            check("draft fb1 same host different path inherits saved key",
                  res.get("ok") is True and calls and calls[0]["api_key"]
                  == "fb1-secret-1111" and calls[0]["base_url"]
                  == "https://fb1.example/v2", {"res": res, "calls": calls})

            # foreign host: no saved key sent, honest missing_api_key
            calls.clear()
            res = route_test("embeddings_fallback1", draft=True,
                             base_url="https://legacy.example/v1")
            check("draft fb1 foreign legacy host refuses without key/network",
                  res.get("ok") is False
                  and res.get("error_category") == "missing_api_key"
                  and "Укажите API-ключ для нового адреса сервера."
                  in (res.get("user_message") or "")
                  and calls == [], {"res": res, "calls": calls})

            # explicit blank form field falls back to legacy/default host
            # but saved fb1 key is bound to saved fb1 host -> refused.
            calls.clear()
            res = route_test("embeddings_fallback1", draft=True, base_url="")
            check("draft fb1 explicit blank base_url does not send key to legacy",
                  res.get("ok") is False
                  and res.get("error_category") == "missing_api_key"
                  and calls == [], {"res": res, "calls": calls})

            calls.clear()
            res = route_test("embeddings_fallback2", draft=True, base_url="")
            check("draft fb2 explicit blank base_url does not send key to fb1",
                  res.get("ok") is False
                  and res.get("error_category") == "missing_api_key"
                  and calls == [], {"res": res, "calls": calls})

            # runtime LLMClient profiles
            runtime = LLMClient("https://chat.test", "", "chat", "primary")
            profiles = runtime._embed_fallback_profiles
            check("runtime LLMClient profiles use fb1/fb2 endpoints/models/keys",
                  profiles == [
                      {"alias": "fallback_1", "base_url": "https://fb1.example/v1",
                       "model": "fb1-model", "key": "fb1-secret-1111"},
                      {"alias": "fallback_2", "base_url": "https://fb2.example/v1",
                       "model": "fb2-model", "key": "fb2-secret-2222"}],
                  {"profiles": profiles})
            rp = ecp.resolve_embedding_profiles()
            check("resolve_embedding_profiles uses fb1/fb2 endpoints/models",
                  rp["fallback_1"].base_url == "https://fb1.example/v1"
                  and rp["fallback_1"].model == "fb1-model"
                  and rp["fallback_2"].base_url == "https://fb2.example/v1"
                  and rp["fallback_2"].model == "fb2-model",
                  {k: {"base": v.base_url, "model": v.model,
                       "inherited": v.inherited} for k, v in rp.items()})

            # secret non-leak in save response and GET config (mask only)
            raw1 = "fb1-secret-1111"
            raw2 = "fb2-secret-2222"
            check("save response does not contain raw embedding secrets",
                  raw1 not in r.text and raw2 not in r.text,
                  {"text": r.text[:500]})
            g = tc.get("/api/config", headers=twa._hdr(twa.ADMIN_ID))
            gj = g.json()
            gtext = json.dumps(gj, ensure_ascii=False)
            gitems = {}
            for it in (gj.get("items") or []):
                gitems[it.get("key")] = it.get("value")
            check("GET config hides raw embedding secrets (configured+last4 only)",
                  raw1 not in gtext and raw2 not in gtext
                  and gitems.get("keys.embedding_fallback_api_key")
                  == {"configured": True, "last4": "1111"}
                  and gitems.get("keys.embedding_fallback_api_key_2")
                  == {"configured": True, "last4": "2222"},
                  {"status": g.status_code,
                   "v1": gitems.get("keys.embedding_fallback_api_key"),
                   "v2": gitems.get("keys.embedding_fallback_api_key_2")})

            # D1: mask value rejected on save
            mask = "\u2022" * 8 + "1111"
            mr = save(tc, {"keys.embedding_fallback_api_key": mask})
            check("mask value rejected 422 on /api/config",
                  mr.status_code == 422
                  and cache.get("keys.embedding_fallback_api_key") == raw1,
                  {"status": mr.status_code, "text": mr.text[:400]})
        finally:
            close_client(tc, old)

        # ── 2. Saved-only fallback1 without legacy/default ────────────────
        tc, cache, conn, old = make_client()
        try:
            hot._cache = cache
            r = save(tc, {
                "models.embedding_fallback_base_url": "",
                "models.embedding_fallback_model": "",
                "models.embedding_fallback1_base_url": "https://onlyfb1.example/v1",
                "models.embedding_fallback1_model": "only-fb1-model",
                "keys.embedding_fallback_api_key": "only-fb1-key",
            })
            check("saved-only fb1 config save 200", r.status_code == 200,
                  {"status": r.status_code, "text": r.text[:300]})
            calls = []

            async def fake_openai2(base_url, api_key="", model="", kind="chat",
                                   timeout=None, **kwargs):
                calls.append({"base_url": base_url, "api_key": api_key,
                              "model": model, "kind": kind})
                return {"ok": True, "status": "ok", "http_status": 200,
                        "latency_ms": 1, "checked_at": "2026-12-25T00:00:00Z"}

            lp.probe_openai = fake_openai2
            routes_mod.reset_llm_test_rate_limit()
            res = tc.post("/api/llm/test", headers=twa._hdr(twa.ADMIN_ID),
                          json={"block": "embeddings_fallback1",
                                "draft": True}).json()
            check("saved-only fb1 probe uses fb1 endpoint/model/key (not default)",
                  res.get("ok") is True and calls == [{
                      "base_url": "https://onlyfb1.example/v1",
                      "api_key": "only-fb1-key",
                      "model": "only-fb1-model", "kind": "embeddings"}],
                  {"res": res, "calls": calls})
            runtime = LLMClient("https://chat.test", "", "chat", "primary")
            profiles = runtime._embed_fallback_profiles
            check("saved-only fb1 runtime profile uses fb1 endpoint/model",
                  any(p["alias"] == "fallback_1"
                      and p["base_url"] == "https://onlyfb1.example/v1"
                      and p["model"] == "only-fb1-model"
                      and p["key"] == "only-fb1-key" for p in profiles),
                  {"profiles": profiles})
            check("saved-only fb1 does not send key to default primary endpoint",
                  all(c["base_url"] != "https://primary-embed.example/v1"
                      for c in calls), {"calls": calls})
        finally:
            close_client(tc, old)

        # ── 3. fb2 inherits fb1 endpoint/model, keeps its own key ─────────
        tc, cache, conn, old = make_client()
        try:
            hot._cache = cache
            r = save(tc, {
                "models.embedding_fallback_base_url": "https://legacy.example/v1",
                "models.embedding_fallback_model": "legacy-model",
                "models.embedding_fallback1_base_url": "https://fb1.example/v1",
                "models.embedding_fallback1_model": "fb1-model",
                "keys.embedding_fallback_api_key": "fb1-key-1111",
                "keys.embedding_fallback_api_key_2": "fb2-key-2222",
            })
            check("inherited fb2 config save 200", r.status_code == 200,
                  {"status": r.status_code, "text": r.text[:300]})
            calls = []

            async def fake_openai3(base_url, api_key="", model="", kind="chat",
                                   timeout=None, **kwargs):
                calls.append({"base_url": base_url, "api_key": api_key,
                              "model": model, "kind": kind})
                return {"ok": True, "status": "ok", "http_status": 200,
                        "latency_ms": 1, "checked_at": "2026-12-25T00:00:00Z"}

            lp.probe_openai = fake_openai3
            routes_mod.reset_llm_test_rate_limit()
            res = tc.post("/api/llm/test", headers=twa._hdr(twa.ADMIN_ID),
                          json={"block": "embeddings_fallback2",
                                "draft": True}).json()
            check("fb2 inheriting fb1 endpoint gets fb1 endpoint/model + own key",
                  res.get("ok") is True and calls == [{
                      "base_url": "https://fb1.example/v1",
                      "api_key": "fb2-key-2222",
                      "model": "fb1-model", "kind": "embeddings"}],
                  {"res": res, "calls": calls})
            calls.clear()
            routes_mod.reset_llm_test_rate_limit()
            res = tc.post("/api/llm/test", headers=twa._hdr(twa.ADMIN_ID),
                          json={"block": "embeddings_fallback1",
                                "draft": True}).json()
            check("fb1 uses key1 only (never fb2 key) at fb1 endpoint",
                  res.get("ok") is True and calls == [{
                      "base_url": "https://fb1.example/v1",
                      "api_key": "fb1-key-1111",
                      "model": "fb1-model", "kind": "embeddings"}],
                  {"res": res, "calls": calls})
        finally:
            close_client(tc, old)

        # ── 4. Cascade: changing fb1 host requires fb2 key; 422, new/revoke ─
        tc, cache, conn, old = make_client()
        try:
            hot._cache = cache
            first = "https://first.example/v1"
            second = "https://second.example/v1"
            r = save(tc, {
                "models.embedding_fallback_base_url": "https://legacy.example/v1",
                "models.embedding_fallback_model": "legacy-model",
                "models.embedding_fallback1_base_url": first,
                "models.embedding_fallback1_model": "fb1-model",
                "keys.embedding_fallback_api_key": "one-1111",
                "keys.embedding_fallback_api_key_2": "two-2222",
            })
            check("cascade setup save 200", r.status_code == 200,
                  {"status": r.status_code, "text": r.text[:300]})
            runtime = LLMClient("https://chat.test", "", "chat", "primary")
            check("cascade setup profiles bound to first host",
                  runtime._embed_fallback_profiles[0]["base_url"] == first
                  and runtime._embed_fallback_profiles[1]["base_url"] == first,
                  {"profiles": runtime._embed_fallback_profiles})

            # moving fb1 while keys unchanged: blocked, mentions fallback 2
            r = save(tc, {"models.embedding_fallback1_base_url": second})
            check("move fb1 host with saved fb1+fb2 keys -> 422, config unchanged",
                  r.status_code == 422
                  and "API-ключ" in r.text
                  and cache.get("models.embedding_fallback1_base_url") == first,
                  {"status": r.status_code, "text": r.text[:500]})

            # new fb1 key only does not authorize moving fb2 key
            r = save(tc, {"models.embedding_fallback1_base_url": second,
                          "keys.embedding_fallback_api_key": "new-one-3333"})
            check("new fb1 key alone still blocked for fb2 key (422)",
                  r.status_code == 422
                  and "Запасная модель 2" in r.text
                  and cache.get("models.embedding_fallback1_base_url") == first
                  and cache.get("keys.embedding_fallback_api_key") == "one-1111",
                  {"status": r.status_code, "text": r.text[:500]})

            # new fb2 key only does not authorize moving fb1 key
            r = save(tc, {"models.embedding_fallback1_base_url": second,
                          "keys.embedding_fallback_api_key_2": "new-two-4444"})
            check("new fb2 key alone still blocked for fb1 key (422)",
                  r.status_code == 422
                  and cache.get("models.embedding_fallback1_base_url") == first
                  and cache.get("keys.embedding_fallback_api_key_2") == "two-2222",
                  {"status": r.status_code, "text": r.text[:500]})

            # runtime unchanged after rejected saves
            check("runtime profiles unchanged after rejected cascade saves",
                  runtime._embed_fallback_profiles[0]["base_url"] == first
                  and runtime._embed_fallback_profiles[1]["base_url"] == first
                  and runtime._embed_fallback_profiles[1]["key"] == "two-2222",
                  {"profiles": runtime._embed_fallback_profiles})

            # both new keys in one atomic batch -> 200
            r = save(tc, {
                "models.embedding_fallback1_base_url": second,
                "keys.embedding_fallback_api_key": "new-one-3333",
                "keys.embedding_fallback_api_key_2": "new-two-4444",
            })
            check("new fb1+fb2 keys in same batch allow host move (200)",
                  r.status_code == 200
                  and cache.get("models.embedding_fallback1_base_url") == second
                  and cache.get("keys.embedding_fallback_api_key_2")
                  == "new-two-4444", {"status": r.status_code,
                                      "text": r.text[:400]})
            check("runtime profiles follow new second host/keys",
                  runtime._embed_fallback_profiles[0] == {
                      "alias": "fallback_1", "base_url": second,
                      "model": "fb1-model", "key": "new-one-3333"}
                  and runtime._embed_fallback_profiles[1] == {
                      "alias": "fallback_2", "base_url": second,
                      "model": "fb1-model", "key": "new-two-4444"},
                  {"profiles": runtime._embed_fallback_profiles})

            # revoke path: move fb1 back to first while revoking keys
            r = save(tc, {
                "models.embedding_fallback1_base_url": first,
                "keys.embedding_fallback_api_key": "",
                "keys.embedding_fallback_api_key_2": "",
            })
            check("revoke fallback keys allows host move (200)",
                  r.status_code == 200
                  and cache.get("keys.embedding_fallback_api_key") == ""
                  and cache.get("keys.embedding_fallback_api_key_2") == "",
                  {"status": r.status_code, "text": r.text[:400]})
            check("runtime profiles empty after revoke (no legacy/env key)",
                  runtime._embed_fallback_profiles == [],
                  {"profiles": runtime._embed_fallback_profiles})

            # revoke only fb2 while new fb1 key supplied allows move
            r = save(tc, {
                "models.embedding_fallback_base_url": "",
                "models.embedding_fallback_model": "",
                "models.embedding_fallback1_base_url": second,
                "models.embedding_fallback1_model": "fb1-model",
                "keys.embedding_fallback_api_key": "final-one-5555",
                "keys.embedding_fallback_api_key_2": "",
            })
            check("new fb1 key + revoked fb2 key allows move (200)",
                  r.status_code == 200
                  and cache.get("models.embedding_fallback1_base_url") == second
                  and cache.get("keys.embedding_fallback_api_key")
                  == "final-one-5555"
                  and cache.get("keys.embedding_fallback_api_key_2") == "",
                  {"status": r.status_code, "text": r.text[:400]})
            check("runtime profiles only fb1 after fb2 revoke",
                  len(runtime._embed_fallback_profiles) == 1
                  and runtime._embed_fallback_profiles[0]["alias"] == "fallback_1"
                  and runtime._embed_fallback_profiles[0]["base_url"] == second
                  and runtime._embed_fallback_profiles[0]["key"]
                  == "final-one-5555",
                  {"profiles": runtime._embed_fallback_profiles})
        finally:
            close_client(tc, old)

        # ── 5. Provider echo redaction + log/response secret non-leak ─────
        tc, cache, conn, old = make_client()
        try:
            hot._cache = cache
            secret = "sk-R4-SYNTH-ECHO-9876"
            r = save(tc, {
                "models.llm_base_url": "https://echo.example/v1",
                "models.llm_model_name": "m1",
                "keys.llm_api_key": secret,
            })
            check("echo setup save 200", r.status_code == 200,
                  {"status": r.status_code})
            lp.probe_openai = old_probe
            logs = []

            class _Capture(logging.Handler):
                def emit(self, record):
                    logs.append(self.format(record))

            handler = _Capture()
            root_logger = logging.getLogger()
            old_level = root_logger.level
            root_logger.addHandler(handler)
            try:
                class EchoClient(httpx.AsyncClient):
                    def __init__(self, *args, **kwargs):
                        kwargs.pop("transport", None)
                        def _handler(request):
                            return httpx.Response(
                                401,
                                json={"error": {
                                    "message": "Incorrect API key provided: "
                                               + secret + " request_id=req-echo",
                                    "code": "invalid_api_key",
                                    "type": "auth_error"}},
                                headers={"x-request-id": "req-echo"})
                        super().__init__(
                            transport=httpx.MockTransport(_handler), **kwargs)

                httpx.AsyncClient = EchoClient
                routes_mod.reset_llm_test_rate_limit()
                resp = tc.post("/api/llm/test", headers=twa._hdr(twa.ADMIN_ID),
                               json={"block": "direct_main", "draft": False})
                body = resp.json()
                check("provider echo error classified auth, no raw secret in response",
                      resp.status_code == 200
                      and body.get("ok") is False
                      and body.get("error_category") == "auth"
                      and secret not in resp.text
                      and "\u2022\u2022\u2022\u20229876" not in resp.text,
                      {"status": resp.status_code, "body": body})
                full = json.dumps(body, ensure_ascii=False) + "\n".join(logs)
                check("no raw secret or mask leaked into probe response/logs",
                      secret not in full
                      and "Incorrect API key provided: " + secret not in full,
                      {"secret_in_response": secret in json.dumps(body),
                       "secret_in_logs": any(secret in x for x in logs),
                       "body_keys": sorted(body.keys())})
            finally:
                httpx.AsyncClient = old_async_client
                root_logger.removeHandler(handler)
                root_logger.setLevel(old_level)
        finally:
            close_client(tc, old)

        # ── 6. List models draft uses server draft_fields / no foreign key ─
        tc, cache, conn, old = make_client()
        try:
            hot._cache = cache
            r = save(tc, {
                "models.embedding_fallback_base_url": "https://legacy.example/v1",
                "models.embedding_fallback_model": "legacy-model",
                "models.embedding_fallback1_base_url": "https://fb1.example/v1",
                "models.embedding_fallback1_model": "fb1-model",
                "keys.embedding_fallback_api_key": "fb1-secret-1111",
            })
            check("list_models setup save 200", r.status_code == 200,
                  {"status": r.status_code, "text": r.text[:300]})
            seen = []

            class ListClient(httpx.AsyncClient):
                def __init__(self, *args, **kwargs):
                    kwargs.pop("transport", None)

                    def _handler(request):
                        seen.append({
                            "url": str(request.url),
                            "auth": request.headers.get("authorization", "")})
                        return httpx.Response(200, json={
                            "object": "list",
                            "data": [{"id": "m1"}, {"id": "m2"}]})
                    super().__init__(
                        transport=httpx.MockTransport(_handler), **kwargs)

            httpx.AsyncClient = ListClient
            routes_mod.reset_llm_test_rate_limit()
            resp = tc.post("/api/llm/models", headers=twa._hdr(twa.ADMIN_ID),
                           json={"block": "embeddings_fallback1",
                                 "draft": True})
            body = resp.json()
            check("list_models draft fb1 uses fb1 host and key",
                  resp.status_code == 200 and body.get("ok") is True
                  and seen and seen[-1]["url"]
                  == "https://fb1.example/v1/models"
                  and "fb1-secret-1111" in seen[-1]["auth"],
                  {"status": resp.status_code, "body": body, "seen": seen})
            seen.clear()
            routes_mod.reset_llm_test_rate_limit()
            resp = tc.post("/api/llm/models", headers=twa._hdr(twa.ADMIN_ID),
                           json={"block": "embeddings_fallback1",
                                 "draft": True,
                                 "base_url": "https://legacy.example/v1"})
            body = resp.json()
            check("list_models draft fb1 foreign host sends no key/network",
                  body.get("ok") is False
                  and body.get("error_category") == "missing_api_key"
                  and seen == [], {"body": body, "seen": seen})
        finally:
            httpx.AsyncClient = old_async_client
            close_client(tc, old)

        report = {
            "candidate": "915f5d29a378f540cf2ba4b6ac5f4102e52dc05c",
            "checks": OUT,
            "failures": FAIL,
            "total": len(OUT),
            "failed": len(FAIL),
        }
        return report
    finally:
        lp.probe_openai = old_probe
        hot._cache = old_hot_cache
        httpx.AsyncClient = old_async_client


if __name__ == "__main__":
    rep = main()
    out = ("/scratch/worktrees/b09e23f3a1543f6e/P0-ADMIN-RELEASE-2027-01-02-7d94947277c7-d4e7e2d0/evidence/release-2.58.392-p0/checks/r4-properties-backend.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=2)
    print("TOTAL", rep["total"], "FAILURES", rep["failed"])
    sys.exit(1 if rep["failed"] else 0)
