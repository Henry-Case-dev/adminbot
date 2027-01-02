"""P0-2 (25.12.2026) — admin Mini App boot must not hang on Telegram.

Regression contracts:
  * chat_display_info times out a stalled Bot API call and does not cache the
    transient failure;
  * GET /api/access/chats default (boot-critical) never touches Telegram and
    keeps RBAC filtering + fallback title;
  * GET /api/access/chats?display=1 enriches concurrently under an overall
    timeout (slow Bot API can only downgrade secondary titles to the honest
    fallback, never hang the response);
  * chat_links admin probes and non-admin link listing are bounded and remain
    fail-closed (a user does not gain visibility when Telegram hangs);
  * global admin listing still needs no Telegram admin probe.
"""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from services import chat_links, roles as roles_srv
from web.api import access as access_api
from web.api import avatars
from web.api import chat_links as links_api


class _Conn:
    def __init__(self, rows):
        self._rows = rows

    async def fetch(self, _sql, _user_id):
        return self._rows


class _Acquire:
    def __init__(self, rows):
        self._rows = rows

    async def __aenter__(self):
        return _Conn(self._rows)

    async def __aexit__(self, *exc):
        return False


class _Pool:
    def __init__(self, rows):
        self._rows = rows

    def acquire(self):
        return _Acquire(self._rows)


@pytest.fixture(autouse=True)
def _clean_avatar_caches():
    caches = (avatars._avatar_cache, avatars._chat_info_cache,
              avatars._username_cache, avatars._user_photo_cache,
              avatars._user_name_cache)
    for cache in caches:
        cache.clear()
    yield
    for cache in caches:
        cache.clear()


def _patch_access_env(monkeypatch, rows):
    async def fake_access_for(user_id, cache=None):
        return SimpleNamespace(is_global_admin=False, is_local_admin=True,
                               rank=20)

    monkeypatch.setattr(roles_srv, "access_for", fake_access_for)
    monkeypatch.setattr(access_api, "get_cache", lambda _r: None)
    monkeypatch.setattr(access_api, "_pool", lambda _cache: _Pool(rows))


async def _call_chats(user_id=777, **kwargs):
    return await access_api.access_chats(
        request=SimpleNamespace(),
        user=SimpleNamespace(id=user_id),
        **kwargs,
    )


@pytest.mark.asyncio
async def test_chat_display_info_timeout_is_bounded_and_not_cached(monkeypatch):
    started = asyncio.Event()

    class HangingBot:
        async def get_chat(self, _chat_id):
            started.set()
            await asyncio.Event().wait()

    monkeypatch.setattr(avatars.web_runtime, "get_web_bot",
                        lambda: HangingBot())
    monkeypatch.setattr(avatars, "_CHAT_INFO_TIMEOUT_SECONDS", 0.05)

    t0 = time.monotonic()
    info = await avatars.chat_display_info(-100777)
    elapsed = time.monotonic() - t0

    assert started.is_set(), "Bot API call was not attempted"
    assert elapsed < 1.0, f"get_chat timeout not enforced: {elapsed:.2f}s"
    assert info == {"title": None, "photo_file_id": None}
    assert -100777 not in avatars._chat_info_cache, \
        "transient timeout failure must not be cached"

    # Cache-only helper feeds the boot path; it returns a copy and never
    # touches Telegram.
    assert avatars.chat_display_info_cached(-100777) == {}
    avatars._cache_put(avatars._chat_info_cache, -100777,
                       {"title": "Кэш", "photo_file_id": "p1"})
    cached = avatars.chat_display_info_cached(-100777)
    assert cached == {"title": "Кэш", "photo_file_id": "p1"}
    cached["title"] = "changed"
    assert avatars.chat_display_info_cached(-100777)["title"] == "Кэш"


@pytest.mark.asyncio
async def test_access_chats_boot_default_never_waits_for_telegram(monkeypatch):
    rows = [
        {"chat_id": -100123, "chat_role": "local_admin", "is_active": True},
        {"chat_id": -100999, "chat_role": None, "is_active": True},
    ]
    _patch_access_env(monkeypatch, rows)

    async def _boom(_chat_id):
        raise AssertionError("Bot API must not be called on boot default")

    monkeypatch.setattr(access_api, "chat_display_info", _boom)

    t0 = time.monotonic()
    res = await _call_chats()
    elapsed = time.monotonic() - t0

    assert elapsed < 0.5
    ids = [c["chat_id"] for c in res]
    assert -100123 in ids and -100999 not in ids
    granted = [c for c in res if c["chat_id"] == -100123][0]
    assert granted["title"] == "Чат -100123"
    assert granted["access"] == "local_admin"
    dm = [c for c in res if c.get("is_dm")]
    assert dm and dm[0]["chat_id"] == 777


@pytest.mark.asyncio
async def test_access_chats_display_enrichment_is_concurrent_and_bounded(
        monkeypatch):
    rows = [
        {"chat_id": -100111, "chat_role": "local_admin", "is_active": True},
        {"chat_id": -100222, "chat_role": "local_admin", "is_active": True},
    ]
    _patch_access_env(monkeypatch, rows)
    monkeypatch.setattr(
        access_api, "_CHAT_DISPLAY_ENRICH_TIMEOUT_SECONDS", 0.15)

    calls = []
    slow_started = asyncio.Event()

    async def fake_display(chat_id):
        calls.append(chat_id)
        if chat_id == -100111:
            # Must run in parallel with -100222; otherwise the barrier times
            # out and the quick title is lost.
            await asyncio.wait_for(slow_started.wait(), timeout=0.5)
            return {"title": "Быстрый чат", "photo_file_id": "photo-1"}
        slow_started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(access_api, "chat_display_info", fake_display)

    t0 = time.monotonic()
    res = await _call_chats(display=True)
    elapsed = time.monotonic() - t0

    assert elapsed < 1.0, f"display enrichment not bounded: {elapsed:.2f}s"
    assert set(calls) == {-100111, -100222}, \
        "enrichment calls must start concurrently"
    by_id = {row["chat_id"]: row for row in res}
    assert by_id[-100111]["title"] == "Быстрый чат"
    assert by_id[-100111]["photo_file_id"] == "photo-1"
    assert by_id[-100222]["title"] == "Чат -100222"


@pytest.mark.asyncio
async def test_is_chat_admin_timeout_is_bounded_and_fail_closed(monkeypatch):
    started = asyncio.Event()

    class HangingBot:
        async def get_chat_member(self, **_kwargs):
            started.set()
            await asyncio.Event().wait()

    monkeypatch.setattr(chat_links, "TELEGRAM_ADMIN_CHECK_TIMEOUT_SECONDS",
                        0.05)

    t0 = time.monotonic()
    allowed = await chat_links.is_chat_admin(HangingBot(), -1001, 77)
    elapsed = time.monotonic() - t0

    assert started.is_set()
    assert elapsed < 1.0, f"get_chat_member timeout not enforced: {elapsed:.2f}s"
    assert allowed is False, "timeout must fail closed"


@pytest.mark.asyncio
async def test_list_chat_links_non_admin_hanging_telegram_fails_closed(
        monkeypatch):
    link = {
        "link_id": "cl_boot", "source_chat_id": -1001,
        "target_chat_id": -1002, "permissions": {}, "topics": [],
        "initiators": [], "data_classes": [], "actions": [],
        "created_at": 1700000000, "expires_at": None,
        "revoked_at": None, "revoked_by": None, "revoke_reason": "",
    }

    class HangingBot:
        async def get_chat_member(self, **_kwargs):
            await asyncio.Event().wait()

    async def fake_access_for(user_id, cache=None):
        return SimpleNamespace(is_global_admin=False, is_local_admin=False,
                               rank=10)

    async def fake_schema(_db):
        return None

    async def fake_all(_db, include_revoked=False):
        return [link]

    async def fake_dependents(_db, _link_id):
        return []

    monkeypatch.setattr(links_api.roles_srv, "access_for", fake_access_for)
    monkeypatch.setattr(links_api, "get_cache", lambda _r: None)
    monkeypatch.setattr(links_api, "_db", lambda: object())
    monkeypatch.setattr(links_api.chat_links, "ensure_schema", fake_schema)
    monkeypatch.setattr(links_api.chat_links, "list_all_links", fake_all)
    monkeypatch.setattr(links_api.chat_links, "list_link_dependents",
                        fake_dependents)
    monkeypatch.setattr(links_api.web_runtime, "get_web_bot",
                        lambda: HangingBot())
    monkeypatch.setattr(links_api.chat_links,
                        "TELEGRAM_ADMIN_CHECK_TIMEOUT_SECONDS", 0.05)

    t0 = time.monotonic()
    res = await links_api.list_chat_links(
        request=SimpleNamespace(), user=SimpleNamespace(id=55))
    elapsed = time.monotonic() - t0

    assert elapsed < 1.0, f"link listing not bounded: {elapsed:.2f}s"
    assert res["is_global_admin"] is False
    assert res["links"] == [], "timed-out admin probe must not expose links"


@pytest.mark.asyncio
async def test_list_chat_links_global_admin_skips_telegram_probe(monkeypatch):
    link = {
        "link_id": "cl_global", "source_chat_id": -1001,
        "target_chat_id": -1002, "permissions": {}, "topics": [],
        "initiators": [], "data_classes": [], "actions": [],
        "created_at": 1700000000, "expires_at": None,
        "revoked_at": None, "revoked_by": None, "revoke_reason": "",
    }

    class ExplodingBot:
        async def get_chat_member(self, **_kwargs):
            raise AssertionError("global admin listing must not probe Telegram")

    async def fake_access_for(user_id, cache=None):
        return SimpleNamespace(is_global_admin=True, is_local_admin=True,
                               rank=100)

    async def fake_schema(_db):
        return None

    async def fake_all(_db, include_revoked=False):
        return [link]

    async def fake_dependents(_db, _link_id):
        return []

    monkeypatch.setattr(links_api.roles_srv, "access_for", fake_access_for)
    monkeypatch.setattr(links_api, "get_cache", lambda _r: None)
    monkeypatch.setattr(links_api, "_db", lambda: object())
    monkeypatch.setattr(links_api.chat_links, "ensure_schema", fake_schema)
    monkeypatch.setattr(links_api.chat_links, "list_all_links", fake_all)
    monkeypatch.setattr(links_api.chat_links, "list_link_dependents",
                        fake_dependents)
    monkeypatch.setattr(links_api.web_runtime, "get_web_bot",
                        lambda: ExplodingBot())

    res = await links_api.list_chat_links(
        request=SimpleNamespace(), user=SimpleNamespace(id=9))
    assert res["is_global_admin"] is True
    assert len(res["links"]) == 1
    assert res["links"][0]["link_id"] == "cl_global"
