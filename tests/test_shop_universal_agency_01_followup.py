"""SHOP-UNIVERSAL-AGENCY-01 follow-up — blocker fixes B1–B5.

Covers the independent reviewer's findings: hardened SourceReader path
denial/symlinks, media_download module/resource protections and streaming,
simple/free/adaptive wiring for every new capability, canonical
summary/analytics/shop-moderation capabilities, durable referenced media
artifacts, plus preserve existing policy/contracts.  Real product handlers,
ToolRouter, direct execution, durable stores and source reader are exercised;
only external transport/LLM/Telegram boundaries are fakes.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import subprocess
import time
import types
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import (
    action_policy,
    capability_catalog as catalog,
    capability_registry as caps,
    chat_params,
    direct_capabilities as direct,
    direct_execution as dx,
    direct_l1 as l1,
    free_tasks,
    hot_config as hot,
    managed_directives as md,
    media_artifacts,
    summary_aliases,
    tool_result,
    tool_schemas,
)
from services import deploy_identity as di
from services import media_download
from services import source_reader as sr
from services.llm_client import LLMChatResult, LLMToolCall
from services.persistent_throttling import CooldownTracker
from services.safe_fetch import SafeFetchError
from services.tool_loop import chat_with_tools
from services.tool_router import ToolContext, ToolDeps, ToolRouter

CHAT = -1001234567890
OTHER_CHAT = -1009999999999
USER = 1
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c020000000b4944415478da6364f80f00010501012718e3660000000049454e44ae426082")
_VALID_MP4 = bytes.fromhex("0000001c6674797069736f6d0000020069736f6d69736f326d703431000000086d6f6f76000000186d64617400000000000000000000000000000000")
NEW_CAPABILITIES = (
    "send_message", "send_media", "media_fetch", "participants",
    "parameters_read", "parameters_write", "behavior_modules_read",
    "behavior_modules_write", "chat_analytics", "chat_summary",
    "shop_service_request",
)


class _GateCache:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get(self, key, default=None):
        return self.values.get(key, default)

    async def get_chat_params(self, chat_id):
        return {}


class _CfgCache(_GateCache):
    pg_available = True
    pg = None

    def __init__(self, values=None):
        super().__init__({"flags.summary_enabled": True, **(values or {})})
        self.set_calls = []

    def roles(self):
        return {"global_admin": {"role_type": "global_admin"},
                "user": {"role_type": "user"}}

    def get_role(self, uid):
        return "global_admin" if int(uid) == 1 else "user"

    def get_permissions_by_telegram_id(self, uid):
        from services.permissions import Permissions
        if int(uid) == 1:
            return Permissions.from_dict({"wildcard": True})
        return Permissions.from_dict({})

    async def set(self, key, value, category):
        self.set_calls.append((key, value, category))
        self.values[key] = value


@pytest.fixture(autouse=True)
def _reset_caps():
    caps.reset_cache()
    yield
    caps.reset_cache()


class _FakeBot:
    def __init__(self, *, fail_photo=False):
        self.sent_text: list = []
        self.sent_media: list = []
        self.photo_attempts = 0
        self.fail_photo = fail_photo
        self._next = 700

    async def send_message(self, chat_id, text, **kwargs):
        self.sent_text.append((int(chat_id), str(text), dict(kwargs)))
        self._next += 1
        return SimpleNamespace(message_id=self._next)

    async def send_photo(self, chat_id, photo, **kwargs):
        self.photo_attempts += 1
        if self.fail_photo:
            raise RuntimeError("telegram photo failed")
        if hasattr(photo, "path"):
            data = Path(photo.path).read_bytes()
        else:
            data = bytes(getattr(photo, "data", b""))
        self.sent_media.append((int(chat_id), data, dict(kwargs)))
        self._next += 1
        return SimpleNamespace(message_id=self._next)

    async def send_video(self, chat_id, video, **kwargs):
        return await self.send_photo(chat_id, video, **kwargs)

    async def send_audio(self, chat_id, audio, **kwargs):
        return await self.send_photo(chat_id, audio, **kwargs)

    async def send_document(self, chat_id, document, **kwargs):
        return await self.send_photo(chat_id, document, **kwargs)

    async def send_voice(self, chat_id, voice, **kwargs):
        return await self.send_photo(chat_id, voice, **kwargs)

    async def send_animation(self, chat_id, animation, **kwargs):
        return await self.send_photo(chat_id, animation, **kwargs)


class _StreamFetcher:
    """Streaming transport double; fetch() is forbidden to prove streaming."""

    def __init__(self, payload=PNG, *, error=None, profiles=None):
        self.payload = payload
        self.error = error
        self.profiles = profiles if profiles is not None else []
        self.max_bytes: list = []
        self.urls: list = []

    async def stream_to_file(self, url, dest_path, **kwargs):
        self.urls.append(url)
        self.profiles.append(kwargs.get("profile"))
        self.max_bytes.append(kwargs.get("max_bytes"))
        if self.error is not None:
            raise self.error
        Path(dest_path).write_bytes(self.payload)
        return len(self.payload)

    async def fetch(self, *args, **kwargs):
        raise AssertionError("fetch() loads whole media into memory")


class _FakeDownloader:
    def __init__(self, payload=_VALID_MP4, *, error=None, delay=0.0):
        self.payload = payload
        self.error = error
        self.delay = delay
        self.calls: list = []
        self.paths: list = []

    async def download(self, url, quality=None):
        self.calls.append((url, quality))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        import tempfile
        fd, name = tempfile.mkstemp(prefix="dl-test-", suffix=".mp4")
        os.close(fd)
        Path(name).write_bytes(self.payload)
        self.paths.append(Path(name))
        return Path(name)


def _router(bot=None, *, db=None, downloader=None, cooldown=None,
            source_reader=None):
    deps = ToolDeps(search=MagicMock(), memory=MagicMock(), db=db,
                    downloader=downloader, source_reader=source_reader)
    if cooldown is not None:
        deps.download_cooldown = cooldown
    return ToolRouter(deps)


def _ctx(*, bot=None, query="q", chat_id=CHAT, user_id=USER, run_id="run",
         **kwargs):
    return ToolContext(chat_id, query, bot=bot, user_id=user_id,
                       run_id=run_id, **kwargs)


def _git(root: Path, *args: str):
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, text=True, timeout=30)


# ── B1: SourceReader path security ─────────────────────────────────────────

@pytest.mark.parametrize("path", [
    ".session", "bot.session", "bot.session-wal", "bot.session-shm",
    "state.sqlite", "state.sqlite3", "state.sqlite-wal", "state.sqlite3-shm",
    "state.sqlite-journal", "state.sqlite3-journal",
    "local_database.db-journal", "state.db-journal",
    "state.db3", "state.db3-journal", "state.db3-wal", "state.db3-shm",
    "STATE.DB3-JOURNAL", "state.sqlite3-JOURNAL",
    "local_database.db", "docker/telegram-bot-api/123:token/file.mp4",
    "var/image_artifacts/x.png", ".git/config", ".ssh/id_rsa",
    ".deploy/release.json", "backups/secret.txt", ".env",
])
def test_b1_path_denylist_new_credentials_sessions_and_runtime(path):
    assert di.path_is_denied(path) is True
    assert sr.path_is_denied(path) is True


def test_b1_path_denylist_preserves_public_docs_and_sources():
    for allowed in (".env.example", "README.md", "docs/guide.md",
                    "services/source_reader.py", "tests/test_x.py",
                    "docker/Dockerfile"):
        assert di.path_is_denied(allowed) is False, allowed
        assert sr.path_is_denied(allowed) is False, allowed


@pytest.mark.asyncio
async def test_b1_local_provider_denies_symlink_dirs_files_and_new_patterns(
        tmp_path):
    repo = "Henry-Case-dev/adminbot"
    root = tmp_path / "app"
    for rel, body in {
        "README.md": b"ALLOWED-README\n",
        "docs/guide.md": b"ALLOWED-DOC\n",
        ".env": b"TOKEN=SECRET-NOT-LEAK\n",
        "bot.session": b"SESSION-NOT-LEAK\n",
        "bot.session-wal": b"SESSION-WAL-NOT-LEAK\n",
        "state.sqlite": b"SQLITE-NOT-LEAK\n",
        "state.sqlite3": b"SQLITE3-NOT-LEAK\n",
        "state.sqlite-journal": b"SQLITE-JOURNAL-NOT-LEAK\n",
        "state.sqlite3-journal": b"SQLITE3-JOURNAL-NOT-LEAK\n",
        "state.db3": b"DB3-NOT-LEAK\n",
        "state.db3-journal": b"DB3-JOURNAL-NOT-LEAK\n",
        "local_database.db": b"DB-NOT-LEAK\n",
        "local_database.db-journal": b"DB-JOURNAL-NOT-LEAK\n",
        "docker/telegram-bot-api/123:token/file.mp4": b"TGAPI-NOT-LEAK\n",
        "var/image_artifacts/x.png": b"VAR-NOT-LEAK\n",
        ".git/config": b"GIT-NOT-LEAK\n",
        "backups/secret.txt": b"BACKUP-NOT-LEAK\n",
    }.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    (tmp_path / "outside.txt").write_text("OUTSIDE-NOT-LEAK\n",
                                          encoding="utf-8")
    symlinks = {
        "docs/backups_link": root / "backups",
        "docs/secret_link.txt": root / "backups" / "secret.txt",
        "docs/git_link": root / ".git",
        "docs/outside_link.txt": tmp_path / "outside.txt",
    }
    made = []
    try:
        for rel, target in symlinks.items():
            link = root / rel
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target)
            made.append(link)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is not permitted on this host")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.invalid")
    _git(root, "config", "user.name", "Test")
    _git(root, "remote", "add", "origin", f"https://github.com/{repo}.git")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "snapshot")
    identity = di.collect_identity(root)
    record = sr.resolve_local_source(
        runtime_root=root, configured_root="", repo_origin=repo,
        identity_reader=lambda _r: identity)
    provider = sr.LocalSnapshotProvider(
        root, repo_origin=repo, identity_reader=lambda _r: identity,
        source=record)
    commit = (await provider.resolve_commit(repo, "main"))
    assert commit
    # Allowed source/docs still readable.
    for rel, marker in (("README.md", b"ALLOWED-README"),
                        ("docs/guide.md", b"ALLOWED-DOC")):
        source = await provider.read_file(repo, commit, rel)
        assert source is not None and marker in source.data
    denied = [
        ".env", "bot.session", "bot.session-wal", "state.sqlite",
        "state.sqlite3", "state.sqlite-journal", "state.sqlite3-journal",
        "state.db3", "state.db3-journal", "local_database.db",
        "local_database.db-journal",
        "docker/telegram-bot-api/123:token/file.mp4",
        "var/image_artifacts/x.png", ".git/config", "backups/secret.txt",
        "docs/backups_link/secret.txt", "docs/secret_link.txt",
        "docs/git_link/config", "docs/outside_link.txt",
        "../outside.txt", "docs/../../outside.txt",
    ]
    for rel in denied:
        with pytest.raises(sr.SourceFetchError) as excinfo:
            await provider.read_file(repo, commit, rel)
        assert excinfo.value.code == sr.ERR_PATH_DENIED, (rel, excinfo.value)
        text = str(excinfo.value)
        assert "NOT-LEAK" not in text


# ── B2: media fetch gates, streaming, limits, cooldown ──────────────────────

@pytest.mark.asyncio
async def test_b2_module_disabled_hides_fetch_and_returns_typed_error(
        monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(hot, "_cache", _GateCache(
        {"flags.download_enabled": False}))
    downloader = _FakeDownloader()
    bot = _FakeBot()
    router = _router(bot=bot, downloader=downloader)
    names = [t["function"]["name"]
             for t in await tool_schemas.active_tools_for_chat(CHAT)]
    assert "fetch_media" not in names
    state = await caps.resolve("media_fetch", CHAT, use_cache=False)
    assert state.status == caps.STATUS_DISABLED
    assert state.reason_code == "capability_disabled"
    payload = json.loads(await router.dispatch(
        "fetch_media", {"url": "https://example.com/x.png"}, _ctx(bot=bot)))
    assert payload["status"] == "error"
    assert payload["reason"] == "capability_disabled"
    assert downloader.calls == []
    assert list((tmp_path / "artifacts").glob("**/med_*")) == []
    # Enabling the canonical chat gate makes tool + metadata ready.
    monkeypatch.setattr(hot, "_cache", _GateCache(
        {"flags.download_enabled": True}))
    names_on = [t["function"]["name"]
                for t in await tool_schemas.active_tools_for_chat(CHAT)]
    assert "fetch_media" in names_on
    state_on = await caps.resolve("media_fetch", CHAT, use_cache=False)
    assert state_on.status == caps.STATUS_READY


@pytest.mark.asyncio
async def test_b2_streams_link_to_artifact_without_memory_and_respects_cooldown(
        monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(hot, "_cache", _GateCache({
        "flags.download_enabled": True,
        "limits.download_cooldown": 30,
    }))
    fetcher = _StreamFetcher(PNG)
    monkeypatch.setattr("services.safe_fetch.SafeFetcher",
                        lambda *a, **k: fetcher)
    bot = _FakeBot()
    cooldown = CooldownTracker(30.0)
    router = _router(bot=bot, cooldown=lambda: cooldown)
    ctx = _ctx(bot=bot, query="скачай картинку")
    out = json.loads(await router.dispatch(
        "fetch_media", {"url": "https://example.com/pic.png"}, ctx))
    assert out["status"] == "ok"
    assert fetcher.profiles == ["image"]
    assert fetcher.urls == ["https://example.com/pic.png"]
    artifact = media_artifacts.load_artifact(out["artifact"]["asset_id"],
                                             chat_id=CHAT)
    assert artifact is not None and artifact.path.read_bytes() == PNG
    # Real cooldown is burned only after success; next fetch is refused.
    second = json.loads(await router.dispatch(
        "fetch_media", {"url": "https://example.com/pic2.png"}, ctx))
    assert second["status"] == "error" and second["reason"] == "cooldown"
    assert len(fetcher.urls) == 1
    assert bot.sent_media == []


@pytest.mark.asyncio
async def test_b2_platform_downloader_oversize_timeout_and_reply_paths(
        monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(hot, "_cache", _GateCache(
        {"flags.download_enabled": True}))
    bot = _FakeBot()
    ctx = _ctx(bot=bot, query="скачай видео")
    # Valid platform URL through canonical VideoDownloader contract.
    downloader = _FakeDownloader(_VALID_MP4)
    router = _router(bot=bot, downloader=downloader)
    ok = json.loads(await router.dispatch(
        "fetch_media", {"url": "https://youtube.com/watch?v=abc"}, ctx))
    assert ok["status"] == "ok"
    assert ok["artifact"]["kind"] == "video"
    assert downloader.calls == [("https://youtube.com/watch?v=abc", None)]
    artifact = media_artifacts.load_artifact(ok["artifact"]["asset_id"],
                                             chat_id=CHAT)
    assert artifact is not None and artifact.path.read_bytes() == \
        _VALID_MP4
    # Oversize protection uses the canonical limit; failed download leaves no
    # artifact and no partial success.
    monkeypatch.setattr("services.tool_router._DOWNLOAD_NATIVE_MAX_BYTES", 5)
    big_dl = _FakeDownloader(b"0123456789")
    big = json.loads(await _router(bot=bot, downloader=big_dl).dispatch(
        "fetch_media", {"url": "https://vimeo.com/123"}, ctx))
    assert big["status"] == "error" and big["reason"] == "too_many_bytes"
    assert big_dl.paths and not big_dl.paths[0].exists()
    # Timeout from the existing download timeout contract.
    monkeypatch.setattr("services.tool_router._DOWNLOAD_NATIVE_MAX_BYTES",
                        2_000_000_000)
    monkeypatch.setattr("services.tool_router._DOWNLOAD_TOOL_TIMEOUT", 0.01)
    slow = _FakeDownloader(b"slow", delay=0.2)
    timed = json.loads(await _router(bot=bot, downloader=slow).dispatch(
        "fetch_media", {"url": "https://youtube.com/watch?v=slow"}, ctx))
    assert timed["status"] == "error" and timed["reason"] == "timeout"
    monkeypatch.setattr("services.tool_router._DOWNLOAD_TOOL_TIMEOUT", 180.0)
    # Reply media uses streaming Bot API transport with the canonical max.
    replies = {"calls": []}

    async def fake_download_api(bot_arg, file_id, destination, **kwargs):
        replies["calls"].append((file_id, kwargs))
        Path(destination).write_bytes(PNG)

    monkeypatch.setattr(media_download, "download_api_file_to_path",
                        fake_download_api)

    class _Db:
        async def get_media_assets_for_message(self, chat_id, message_id):
            return [{"file_id": "fid-1", "mime": "image/png",
                     "asset_kind": "photo"}]

    reply_ctx = _ctx(bot=bot, query="", reply_source_message_id=55)
    reply_out = json.loads(await _router(bot=bot, db=_Db()).dispatch(
        "fetch_media", {"source": "reply"}, reply_ctx))
    assert reply_out["status"] == "ok"
    assert replies["calls"][0][0] == "fid-1"
    assert replies["calls"][0][1]["max_bytes"] == 2_000_000_000
    assert replies["calls"][0][1]["timeout"] == 180.0
    # Download boundary errors map to honest errors (no artifact).
    async def failing_api(*a, **k):
        raise media_download.MediaDownloadError(
            media_download.STAGE_VALIDATE, media_download.ERROR_OVERSIZED,
            "too big", retryable=False)

    monkeypatch.setattr(media_download, "download_api_file_to_path",
                        failing_api)
    failed = json.loads(await _router(bot=bot, db=_Db()).dispatch(
        "fetch_media", {"source": "reply"}, reply_ctx))
    assert failed["status"] == "error"
    assert failed["reason"] == "too_many_bytes"
    assert bot.sent_media == []


@pytest.mark.asyncio
async def test_b2_stream_uses_common_download_cap_and_reply_send_skips_module_gate(
        monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(hot, "_cache", _GateCache({
        "flags.download_enabled": True}))
    monkeypatch.setattr("services.tool_router._DOWNLOAD_NATIVE_MAX_BYTES", 5)
    fetcher = _StreamFetcher(PNG)
    monkeypatch.setattr("services.safe_fetch.SafeFetcher",
                        lambda *a, **k: fetcher)
    bot = _FakeBot()
    router = _router(bot=bot)
    too_big = json.loads(await router.dispatch(
        "fetch_media", {"url": "https://example.com/big.png"},
        _ctx(bot=bot, query="скачай картинку")))
    assert too_big["status"] == "error"
    assert too_big["reason"] == "too_many_bytes"
    assert fetcher.max_bytes == [5]
    assert list((tmp_path / "artifacts").glob("**/med_*")) == []

    # A media send from an explicit reply uses the canonical Telegram file
    # path; a disabled HTTP-download module must not block that write path.
    monkeypatch.setattr("services.tool_router._DOWNLOAD_NATIVE_MAX_BYTES",
                        2_000_000_000)
    monkeypatch.setattr(hot, "_cache", _GateCache({
        "flags.download_enabled": False}))
    calls = []

    async def fake_download_api(bot_arg, file_id, destination, **kwargs):
        calls.append((file_id, kwargs))
        Path(destination).write_bytes(PNG)

    monkeypatch.setattr(media_download, "download_api_file_to_path",
                        fake_download_api)

    class _Db:
        async def get_media_assets_for_message(self, chat_id, message_id):
            return [{"file_id": "fid-reply", "mime": "image/png",
                     "asset_kind": "photo"}]

    reply_ctx = _ctx(bot=bot, query="отправь это медиа",
                     reply_source_message_id=77)
    sent = json.loads(await _router(bot=bot, db=_Db()).dispatch(
        "send_media", {"source": "reply"}, reply_ctx))
    assert sent["status"] == "success", sent
    assert calls and calls[0][0] == "fid-reply"
    assert sent["kind"] == "photo"
    assert bot.sent_media and bot.sent_media[0][1] == PNG


# ── B3: simple/free/adaptive wiring for new capabilities ────────────────────

def _active_all():
    return tuple(t["function"]["name"]
                 for t in tool_schemas.TOOL_CALLING_TOOLS)


@pytest.mark.asyncio
async def test_b3_simple_chain_derives_and_executes_new_capabilities(
        monkeypatch, tmp_path):
    monkeypatch.setattr(hot, "_cache", _CfgCache())
    bot = _FakeBot()
    router = _router(bot=bot)
    plan = l1.normalize_l1_plan({
        "action": "reply",
        "capabilities_needed": ["send_message", "parameters_read",
                                "behavior_modules_read"],
        "capability_arguments": {
            "send_message": {"text": "привет из simple chain"},
            "parameters_read": {"keys": ["flags.summary_enabled"]},
            "behavior_modules_read": {"action": "list"},
        },
    })
    assert plan is not None
    steps, limitations = dx.derive_simple_steps(
        plan, query="q", ctx=_ctx(bot=bot), announced=_active_all())
    assert [s["tool"] for s in steps] == [
        "send_message", "get_parameters", "get_behavior_modules"]
    assert not limitations and not limitations.unsupported
    raw = await dx.run_simple_tools(
        plan=plan, router=router, ctx=_ctx(bot=bot, query="q"),
        query="q", chat_id=CHAT, correlation_id="simple-new",
        announced=_active_all())
    assert raw is not None
    assert all(r["status"] == "ok" for r in raw.tool_results)
    assert bot.sent_text and bot.sent_text[0][1] == "привет из simple chain"
    params_payload = next(r["data"] for r in raw.tool_results
                          if r["tool"] == "get_parameters")
    assert params_payload["params"][0]["value"] is True


@pytest.mark.asyncio
async def test_b3_real_derive_media_handoff_without_prebuilt_plan(
        monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(hot, "_cache", _CacheWithDownload())
    fetcher = _StreamFetcher(PNG)
    monkeypatch.setattr("services.safe_fetch.SafeFetcher",
                        lambda *a, **k: fetcher)
    bot = _FakeBot()
    router = _router(bot=bot)
    plan = l1.normalize_l1_plan({
        "action": "reply",
        "capabilities_needed": ["media_fetch", "send_media"],
    })
    steps, limitations = dx.derive_simple_steps(
        plan, query="скачай https://example.com/pic.png и отправь",
        ctx=_ctx(bot=bot), announced=_active_all())
    assert [s["tool"] for s in steps] == ["fetch_media", "send_media"]
    assert steps[1]["bind"]["media"]["from_step"] == steps[0]["step_id"]
    assert not limitations.unsupported
    raw = await dx.run_simple_tools(
        plan=plan, router=router, ctx=_ctx(bot=bot),
        query="скачай https://example.com/pic.png и отправь",
        chat_id=CHAT, correlation_id="simple-media",
        announced=_active_all())
    assert raw is not None
    assert [(r["tool"], r["status"]) for r in raw.tool_results] == [
        ("fetch_media", "ok"), ("send_media", "ok")]
    assert len(bot.sent_media) == 1 and bot.sent_media[0][1] == PNG


class _CacheWithDownload(_GateCache):
    def __init__(self):
        super().__init__({"flags.download_enabled": True,
                          "flags.summary_enabled": True})


def test_b3_l1_context_surfaces_catalog_capability_meaning():
    from services import direct_l1
    text = direct_l1.build_l1_context(
        query="сделай сводку за сутки",
        capabilities=("chat_summary", "web_search"))
    assert "chat_summary, web_search" in text
    assert "Смысл доступных действий" in text
    assert "chat_summary (Сводка чата)" in text
    assert "summary/recap" in text
    # Non-catalog legacy capabilities keep the previous exact list bytes.
    legacy = direct_l1.build_l1_context(
        query="q", capabilities=("web_search", "fetch_url"))
    assert "web_search, fetch_url" in legacy
    assert "Смысл доступных действий" not in legacy


def test_b3_summarize_semantic_hours_goes_through_model_arguments():
    plan = l1.normalize_l1_plan({
        "action": "reply", "capabilities_needed": ["chat_summary"]})
    # Without a resolvable period the adaptive orchestrator supplies hours.
    steps, limitations = dx.derive_simple_steps(
        plan, query="сделай краткую сводку", announced=_active_all())
    assert steps == []
    assert any(item["reason"] == "needs_model_arguments"
               for item in limitations.unsupported)
    # Existing canonical period parser resolves "за последние сутки" to 24h.
    steps_day, limitations_day = dx.derive_simple_steps(
        plan, query="сделай сводку за последние сутки",
        announced=_active_all())
    assert [s["tool"] for s in steps_day] == ["summarize_chat"]
    assert steps_day[0]["arguments"] == {"hours": 24}
    assert not limitations_day.unsupported
    # Explicit typed arguments still validate/override normally.
    plan2 = l1.normalize_l1_plan({
        "action": "reply", "capabilities_needed": ["chat_summary"],
        "capability_arguments": {"chat_summary": {"hours": 12}}})
    steps2, limitations2 = dx.derive_simple_steps(
        plan2, query="сделай сводку за последние сутки",
        announced=_active_all())
    assert [s["tool"] for s in steps2] == ["summarize_chat"]
    assert steps2[0]["arguments"] == {"hours": 12}
    assert not limitations2.unsupported


@pytest.mark.asyncio
async def test_b3_typed_argument_validation_rejects_invalid_and_needs_model():
    plan = l1.normalize_l1_plan({
        "action": "reply", "capabilities_needed": ["parameters_write"],
        "capability_arguments": {
            "parameters_write": {"key": "flags.summary_enabled",
                                 "value": {"bad": "type"},
                                 "extra": 1}},
    })
    steps, limitations = dx.derive_simple_steps(
        plan, query="q", announced=_active_all())
    assert steps == []
    assert any(item["reason"] == "invalid_arguments"
               for item in limitations.unsupported)
    plan2 = l1.normalize_l1_plan({
        "action": "reply", "capabilities_needed": ["parameters_write"]})
    steps2, limitations2 = dx.derive_simple_steps(
        plan2, query="q", announced=_active_all())
    assert steps2 == []
    assert any(item["reason"] == "needs_model_arguments"
               for item in limitations2.unsupported)


def test_b3_orchestrator_receives_full_argument_schemas():
    schema = next(t for t in tool_schemas.TOOL_CALLING_TOOLS
                  if t["function"]["name"] == "send_media")
    assert len(schema["function"]["description"]) > 140
    messages = dx._orchestrator_messages(
        query="q", allowlist=[schema], evidence_sources=[], steps_done=[])
    body = messages[-1]["content"]
    assert schema["function"]["description"] in body
    assert "arguments_schema:" in body
    assert '"properties"' in body and '"required"' in body
    assert "asset_id" in body and "reply_to_message_id" in body


@pytest.mark.asyncio
async def test_b3_simple_unsupported_triggers_adaptive_with_full_schema(
        monkeypatch, tmp_path):
    monkeypatch.setattr(hot, "_cache", _CfgCache())
    cache = hot.get_config_cache()
    bot = _FakeBot()
    router = _router(bot=bot)
    plan = l1.normalize_l1_plan({
        "action": "reply", "capabilities_needed": ["parameters_write"]})

    class _OrchLLM:
        def __init__(self):
            self.calls = []

        async def generate(self, messages, **kwargs):
            self.calls.append(messages)
            if len(self.calls) == 1:
                return json.dumps({
                    "action": "call_tool", "tool": "set_parameter",
                    "arguments": {"key": "flags.summary_enabled",
                                  "value": False, "scope": "global"},
                    "reason": "need_write", "evidence_goal": "write"},
                    ensure_ascii=False)
            return json.dumps({"action": "finish", "reason": "done"},
                              ensure_ascii=False)

        async def generate_chat(self, messages, **kwargs):
            return LLMChatResult(content="итог", tool_calls=None,
                                 finish_reason="stop")

    llm = _OrchLLM()
    schema = next(t for t in tool_schemas.TOOL_CALLING_TOOLS
                  if t["function"]["name"] == "set_parameter")
    result = await dx.run_tool_phase(
        plan=plan, router=router, ctx=_ctx(bot=bot, query="выключи сводки"),
        query="выключи сводки", chat_id=CHAT,
        correlation_id="adaptive-param", llm=llm,
        tool_schemas=[schema], emit_trace=False)
    assert llm.calls, "adaptive orchestrator was not invoked"
    assert "arguments_schema:" in llm.calls[0][-1]["content"]
    assert '"key"' in llm.calls[0][-1]["content"]
    assert cache.values["flags.summary_enabled"] is False
    assert result.raw is not None


@pytest.mark.asyncio
async def test_b3_free_task_builds_loop_with_new_safe_tools_and_executes(
        tmp_path):
    from services.database import DatabaseService
    db = DatabaseService(str(tmp_path / "free-followup.db"))
    await db.initialize()
    try:
        active = ("resolve_participants", "get_parameters", "send_message",
                  "generate_image", "shop_service_request")
        free_tasks.setup(db, executor=md._default_executor,
                         active_tools=lambda chat_id: active,
                         clock=lambda: 1700000000)
        sample = SimpleNamespace(
            free_task=l1.FreeTask(
                needed=True, kind=l1.FREE_TASK_ANALYSIS, text="",
                goal="проверь и отправь", capabilities=(
                    "participants", "parameters_read", "send_message",
                    "image_generation")),
            capabilities_needed=("participants", "parameters_read",
                                 "send_message", "image_generation"),
            final_goal="проверь и отправь")
        steps = await free_tasks.build_steps(
            sample.free_task, sample, chat_id=CHAT)
        assert steps and steps[0]["action"] == "loop"
        tools = steps[0]["tools"]
        assert "resolve_participants" in tools
        assert "get_parameters" in tools
        assert "send_message" in tools
        assert "generate_image" not in tools
        assert md.is_free_loop_tool("send_message")
        assert md.is_free_loop_tool("get_parameters")
        assert md.is_safe_loop_tool("shop_service_request")
        free_tasks.reset()

        # Execute a real free durable loop that calls the new send_message
        # capability through ToolRouter -> Telegram transport.
        class _LoopLLM:
            def __init__(self):
                self.round = 0

            async def generate_chat(self, messages, **kwargs):
                if self.round == 0:
                    self.round = 1
                    return LLMChatResult(
                        content=None,
                        tool_calls=[LLMToolCall(
                            id="call1", name="send_message",
                            arguments=json.dumps(
                                {"text": "free-loop-sent"}))],
                        finish_reason="tool_calls")
                return LLMChatResult(content="готово", tool_calls=None,
                                     finish_reason="stop")

            async def generate(self, messages, **kwargs):
                return "готово"

        bot = _FakeBot()
        router = _router(bot=bot)
        sent = []

        async def sender(chat_id, text, reply_to=None):
            sent.append((chat_id, text, reply_to))
            return 42

        created = await md.create_free_directive(
            db, owner_user_id=USER, chat_id=CHAT,
            steps=[{"action": "loop", "goal": "отправь сообщение",
                    "tools": ["send_message"]}],
            trigger={"kind": "at", "at": 1700000000},
            source_text="Отправь сообщение в чат",
            now=1700000000)
        assert created.ok, created.reason_code
        executor = md.build_tool_executor(
            router, bot, sender=sender, db=db, llm=_LoopLLM())
        runner = md.DirectiveRunner(
            db, executor=executor, worker_id="followup-free",
            clock=lambda: 1700000000)
        ran = await runner.run_due(now=1700000000)
        assert ran and ran[0].ok
        assert any(chat == CHAT and text == "free-loop-sent"
                   for chat, text, _ in bot.sent_text)
        assert any(chat == CHAT and text == "готово"
                   for chat, text, _ in sent)
    finally:
        free_tasks.reset()
        await db.close()


# ── B4: summary / analytics / shop-moderation capabilities ──────────────────

@pytest.mark.asyncio
async def test_b4_chat_analytics_uses_real_statistics_measurement():
    from services.database import DatabaseService
    db = DatabaseService(":memory:")
    await db.initialize()
    try:
        rows = [
            (1, 10, "Олег", 100, "кофе утром"),
            (2, 20, "Вася", 101, "кофе вечером"),
            (3, 10, "Олег", 102, "чай"),
        ]
        for row_id, uid, name, ts, text in rows:
            await db.db.execute(
                "INSERT INTO smart_messages(id,user_id,chat_id,text,timestamp,"
                "author_name,is_forward,forward_source) "
                "VALUES(?,?,?,?,?,?,0,'')",
                (row_id, uid, CHAT, text, ts, name))
        await db.db.executemany(
            "INSERT INTO smart_messages_fts(rowid,text) VALUES(?,?)",
            [(row[0], row[4]) for row in rows])
        await db.db.commit()
        monkeypatch = pytest.MonkeyPatch()
        try:
            monkeypatch.setattr(hot, "_cache", _GateCache())
            router = _router(db=db)
            ctx = _ctx(query="сколько раз упоминали кофе")
            out = json.loads(await router.dispatch(
                "get_chat_analytics",
                {"phrase": "кофе", "match_mode": "token",
                 "metric": "messages"}, ctx))
            assert out["status"] == "ok", out
            assert out["value"] == 2
            assert out["unit"] == "messages"
            assert ctx.metric_results, "MetricResult not registered"
            # Negative: multi-token phrase in token mode is honest unsupported.
            bad = json.loads(await router.dispatch(
                "get_chat_analytics",
                {"phrase": "кофе чай", "match_mode": "token"}, ctx))
            assert bad["status"] == "unsupported"
            assert bad["value"] is None
        finally:
            monkeypatch.undo()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_b4_summarize_chat_delegates_dry_run_without_publication(
        monkeypatch):
    from services import summary_generator as sg
    from services import summary_test_run as strun
    from services import telegram_send, web_runtime
    from services.summary_generator import SummaryGenerator

    class _FakeDb:
        async def get_smart_window(self, chat_id, since_ts, limit):
            return [
                {"id": 1, "tg_message_id": 101, "text": "Первое сообщение",
                 "timestamp": 1000, "user_id": 1, "author_name": "A",
                 "reply_to_id": None, "media_type": None},
                {"id": 2, "tg_message_id": 102, "text": "Второе сообщение",
                 "timestamp": 1001, "user_id": 2, "author_name": "B",
                 "reply_to_id": None, "media_type": None},
            ]

        async def get_smart_message_by_tg_id(self, chat_id, tg_message_id):
            return None

    class _FakeMemory:
        def __init__(self):
            self.db = _FakeDb()
            self.writes = 0

        async def compress_and_purge(self, *a, **k):
            self.writes += 1

        async def get_window_messages(self, *a, **k):
            self.writes += 1
            return []

        async def memorize_facts(self, *a, **k):
            self.writes += 1

    async def _limit(chat_id, key, default=None):
        return default

    monkeypatch.setattr(sg, "_chat_limit", _limit)
    llm = MagicMock()
    llm.generate = AsyncMock(side_effect=[
        json.dumps({"schema_version": 2, "threads": [
            {"thread_id": "t1", "topic": "Тема", "message_ids": [101],
             "facts": [{"text": "Важный факт",
                        "evidence_message_ids": [101]}]}],
            "unassigned_message_ids": [102]}),
        json.dumps({"schema_version": 1, "title": "Тестовая статья",
                    "paragraphs": [{"text": "Первый абзац статьи.",
                                    "emphasis": "Первый"}]}),
    ])
    gen = SummaryGenerator(memory=_FakeMemory(), xml=MagicMock(), llm=llm,
                           bot=None, concurrency_pool=MagicMock())
    send_text = MagicMock()
    send_rich = MagicMock()
    monkeypatch.setattr(telegram_send, "send_text", send_text)
    monkeypatch.setattr(telegram_send, "send_rich_message", send_rich)
    web_runtime.reset_web_runtime()
    web_runtime.set_summary_generator(gen)
    try:
        router = _router()
        out = json.loads(await router.dispatch(
            "summarize_chat", {"hours": 6}, _ctx(query="сделай сводку")))
        assert out["status"] == "ok", out
        assert out["dry_run"] is True
        assert out["publication"]["status"] == "not_published"
        assert "абзац статьи" in out["summary"]
        assert gen.memory.writes == 0
        send_text.assert_not_called()
        send_rich.assert_not_called()
        # Missing generator is an honest unavailable error, never fake text.
        web_runtime.reset_web_runtime()
        missing = json.loads(await router.dispatch(
            "summarize_chat", {}, _ctx(query="сводка")))
        assert missing["status"] == "error"
        assert missing["reason"] == "unavailable"
    finally:
        web_runtime.reset_web_runtime()


@pytest.mark.asyncio
async def test_b4_shop_moderation_capability_delegates_checkout_only(
        tmp_path, monkeypatch):
    from handlers import shop as shop_handler
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from services import participant_directory as pdir
    from services import shop_panel as panel
    from tests.test_moderation_duration_handoff_01 import P2_INTENT_RAW
    from tests.test_shop_moderation_intake import (
        BUYER, CHAT as SHOP_CHAT, FakeParticipantsDb, _close, _stack,
    )

    class _FakeMt:
        available = True

        def resolve_username(self, username):
            async def _go():
                if str(username or "").lstrip("@").casefold() == "u6003":
                    return {"kind": "user", "user_id": 6003,
                            "username": "u6003", "first_name": "Сергей",
                            "last_name": "", "is_bot": False,
                            "access_hash": 1}
                return {"kind": "none", "username": ""}
            return _go()

    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    # Keep the legacy handlers.shop fallback out of this isolation check:
    # another test may have left its shop service wired globally.
    previous_shop = shop_handler.get_shop_service()
    shop_handler.setup_shop(None)
    pdir.set_runtime(None)
    participants_db = FakeParticipantsDb([])
    stack = _stack(tmp_path, llm_payload=P2_INTENT_RAW,
                   db=participants_db)
    try:
        stack.bot.sent = []
        stack.bot.edited = []

        async def _send_message(**kwargs):
            stack.bot.sent.append(dict(kwargs))
            return SimpleNamespace(message_id=1000 + len(stack.bot.sent))

        async def _edit_message_text(**kwargs):
            stack.bot.edited.append(dict(kwargs))
            return True

        stack.bot.send_message = _send_message
        stack.bot.edit_message_text = _edit_message_text
        panel_handler.setup_shop_panel(stack.service)
        shop_votes_handler.setup_shop_votes(intake=stack.intake,
                                            lifecycle=None)
        pdir.set_runtime(pdir.ParticipantDirectory(
            participants_db, bot=stack.bot, mtproto=_FakeMt()))
        monkeypatch.setattr(hot, "_cache", _GateCache())
        router = _router(bot=stack.bot)
        ctx = ToolContext(
            SHOP_CHAT, "Бот, запрети @u6003 присылать фото-видео на двое суток",
            bot=stack.bot, user_id=BUYER)
        denied = await router.dispatch(
            "shop_service_request",
            {"service_id": "moderation", "duration_seconds": 172800,
             "action": "media_restrict", "target_username": "u6003",
             "match_media": "photo_video",
             "price_xtr": 0, "chat_id": OTHER_CHAT},
            ToolContext(SHOP_CHAT, "", bot=stack.bot, user_id=BUYER,
                        reply_to_message_id=1))
        assert "no_user_turn" in denied
        out = json.loads(await router.dispatch(
            "shop_service_request",
            {"service_id": "moderation", "duration_seconds": 172800,
             "action": "media_restrict", "target_username": "u6003",
             "match_media": "photo_video",
             "price_xtr": 0, "chat_id": OTHER_CHAT}, ctx))
        assert out["status"] == "handled", out
        assert out["effects_applied"] is False
        session = panel_handler._sessions.get(SHOP_CHAT, BUYER)
        assert session is not None and session.stage == "intake_preview"
        stored = stack.intake._store.session(session.intake_session_id)
        preview = dict(stored.preview or {})
        assert preview["duration_seconds"] == 172800
        assert preview["intent"]["capability"] == "media_restrict"
        assert preview["intent"]["target_user_id"] == 6003
        # Price comes from the canonical catalog (75), not forged argument 0.
        assert int(preview["price_xtr"]) == 75
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert stack.bot.sent and "sp:ic:" in str(stack.bot.sent[-1])
        # Negative: unknown service and forged invalid params fail honestly.
        bad = json.loads(await router.dispatch(
            "shop_service_request", {"service_id": "free_money"}, ctx))
        assert bad["status"] == "error" and bad["reason"] == "invalid_service"
        # No panel service -> unavailable, no fake success.
        panel_handler._panel_service = None
        unavailable = json.loads(await router.dispatch(
            "shop_service_request",
            {"service_id": "moderation", "action": "mute",
             "target_username": "u6003"}, ctx))
        assert unavailable["status"] == "error"
        assert unavailable["reason"] == "unavailable"
    finally:
        shop_handler.setup_shop(previous_shop)
        panel_handler._panel_service = None
        panel_handler._sessions = panel.SessionStore()
        panel_handler.reset_shop_panel_state()
        shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
        pdir.set_runtime(None)
        _close(stack)


def test_b4_policy_classifies_b4_capabilities_without_grant_bypass():
    for tool in ("get_chat_analytics", "summarize_chat",
                 "shop_service_request"):
        cls = action_policy.classify_tool(tool)
        assert cls.known is True
        assert cls.auth_class in caps.AUTH_CLASSES
        assert cls.auth_class not in action_policy.GRANT_AUTH_CLASSES
    assert action_policy.AUTH_CLASS_REQUIREMENT[
        caps.AUTH_SERVICE_REQUEST] == action_policy.REQUIRE_USER_TURN


@pytest.mark.asyncio
async def test_b4_avatar_and_personality_vote_capability_schema_and_plan():
    from services.shop_catalog import NATURAL_PRODUCT_VALUES
    from tests import test_shop_panel as panel_fixture
    decl = catalog.declaration_for_tool("shop_service_request")
    props = decl.schema["function"]["parameters"]["properties"]
    enum = set(props["service_id"]["enum"])
    assert {"avatar", "personality_vote"} <= enum
    assert {"avatar", "personality_vote"} <= NATURAL_PRODUCT_VALUES
    from services import chat_prompts as cp
    assert "personality_vote" in cp.DIRECT_L1_SERVICE_ACTION_ADDENDUM
    assert '"avatar"' in cp.DIRECT_L1_SERVICE_ACTION_ADDENDUM
    for service_id in ("avatar", "personality_vote"):
        plan = l1.normalize_l1_plan({
            "action": "reply", "request_kind": "managed_service",
            "service_id": service_id,
            "service_params": {"description": "смени аватар"}})
        assert plan is not None
        assert plan.request_kind == l1.REQUEST_KIND_MANAGED_SERVICE
        assert plan.service_id == service_id
    # The schema/normalization is canonical; an unrelated invented id still
    # degrades instead of starting any purchase.
    bad = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "managed_service",
        "service_id": "free_money"})
    assert bad.request_kind == l1.REQUEST_KIND_ORDINARY
    assert bad.request_kind_is_degraded() is True


@pytest.mark.asyncio
async def test_b4_avatar_request_requires_upload_then_uses_checkout():
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from services import shop_panel as panel
    from services.shop_catalog import ProductKey
    from services.shop_execution import ShopEffectRegistry
    from tests.test_shop_panel import (
        BUYER, CHAT as SHOP_CHAT, FakeCallback, FakeMessage, add_effect,
        make_stack, settings_values, setup,
    )

    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.AVATAR)
    stack = setup(make_stack(effects=effects, values=settings_values()))
    try:
        stack.bot.sent = []
        stack.bot.edited = []
        router = _router(bot=stack.bot)
        ctx = ToolContext(
            SHOP_CHAT, "Бот, смени себе аватарку",
            bot=stack.bot, user_id=BUYER)
        # Forged price/chat/action fields are ignored; canonical price/chat
        # are used, and the handler itself only opens the image-upload draft.
        out = json.loads(await router.dispatch(
            "shop_service_request",
            {"service_id": "avatar", "price_xtr": 0, "chat_id": OTHER_CHAT,
             "user_id": 999},
            ctx))
        assert out["status"] == "handled", out
        assert out["effects_applied"] is False
        session = panel_handler._sessions.get(SHOP_CHAT, BUYER)
        assert session is not None
        assert session.product_key is ProductKey.AVATAR
        assert session.stage == "awaiting_image"
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert stack.queue.orders == []
        # Confirmation without an uploaded image is refused; no order/invoice.
        no_image = FakeCallback(f"sp:c:{session.token}", user_id=BUYER,
                                chat_id=SHOP_CHAT, bot=stack.bot,
                                message=FakeMessage(
                                    message_id=session.session_message_id
                                    or 900, bot=stack.bot))
        await panel_handler.shop_panel_callback(no_image)
        assert any("изображение" in str(item.get("text") or "").lower()
                   for item in no_image.answers)
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        # Existing upload flow persists the user's actual photo file_id and
        # shows the canonical priced preview; still no order before confirm.
        photo = FakeMessage(
            None, user_id=BUYER, chat_id=SHOP_CHAT, bot=stack.bot,
            photo=[SimpleNamespace(file_id="avatar-natural-file-1",
                                   file_unique_id="uniq-natural-1")])
        await panel_handler.shop_panel_pending_input(photo)
        assert session.stage == "preview"
        assert "Изображение: выбрано" in stack.bot.edited[-1]["text"]
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert stack.queue.orders == []
        confirm = FakeCallback(f"sp:c:{session.token}", user_id=BUYER,
                               chat_id=SHOP_CHAT, bot=stack.bot,
                               message=FakeMessage(
                                   message_id=session.session_message_id
                                   or 900, bot=stack.bot))
        await panel_handler.shop_panel_callback(confirm)
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].product_key is ProductKey.AVATAR
        assert orders[0].quote.terms["payload"]["file_id"] == \
            "avatar-natural-file-1"
        assert len(stack.bot.invoices) == 1
        assert stack.bot.invoices[0]["prices"][0].amount == 80
    finally:
        panel_handler._panel_service = None
        panel_handler._sessions = panel.SessionStore()
        panel_handler.reset_shop_panel_state()
        shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


@pytest.mark.asyncio
async def test_b4_avatar_natural_duration_choice_still_requires_image():
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from services import shop_panel as panel
    from services.shop_catalog import ProductKey
    from services.shop_execution import ShopEffectRegistry
    from tests.test_shop_panel import (
        BUYER, CHAT as SHOP_CHAT, FakeCallback, FakeMessage, add_effect,
        make_stack, settings_values, setup,
    )

    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.AVATAR)
    values = settings_values()
    values["shop.products.avatar.pricing_mode"] = "tiers"
    values["shop.products.avatar.tiers"] = [
        {"duration_seconds": 3600, "price_xtr": 22, "label": "1 час"},
        {"duration_seconds": 86400, "price_xtr": 80, "label": "24 часа"},
    ]
    stack = setup(make_stack(effects=effects, values=values))
    try:
        stack.bot.sent = []
        stack.bot.edited = []
        router = _router(bot=stack.bot)
        ctx = ToolContext(
            SHOP_CHAT, "Бот, смени аватар на необычный срок",
            bot=stack.bot, user_id=BUYER)
        out = json.loads(await router.dispatch(
            "shop_service_request",
            {"service_id": "avatar", "duration_seconds": 12345}, ctx))
        assert out["status"] == "handled", out
        session = panel_handler._sessions.get(SHOP_CHAT, BUYER)
        assert session is not None and session.product_key is ProductKey.AVATAR
        assert session.stage == "awaiting_tier"
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        choose = FakeCallback(f"sp:tw:{session.token}:3600",
                              user_id=BUYER, chat_id=SHOP_CHAT,
                              bot=stack.bot,
                              message=FakeMessage(
                                  message_id=session.session_message_id
                                  or 900, bot=stack.bot))
        await panel_handler.shop_panel_callback(choose)
        assert session.stage == "awaiting_image"
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        photo = FakeMessage(
            None, user_id=BUYER, chat_id=SHOP_CHAT, bot=stack.bot,
            photo=[SimpleNamespace(file_id="avatar-natural-tier-file",
                                   file_unique_id="uniq-tier-1")])
        await panel_handler.shop_panel_pending_input(photo)
        assert session.stage == "preview"
        assert "1 час" in stack.bot.edited[-1]["text"]
        assert stack.store.list_by_user(BUYER) == []
    finally:
        panel_handler._panel_service = None
        panel_handler._sessions = panel.SessionStore()
        panel_handler.reset_shop_panel_state()
        shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


@pytest.mark.asyncio
async def test_b4_personality_vote_request_previews_and_confirms_via_intake(
        tmp_path, monkeypatch):
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from services import shop_panel as panel
    from services.shop_catalog import ProductKey
    from tests.test_shop_moderation_intake import (
        BUYER, CHAT as SHOP_CHAT, _close, _stack,
    )
    from tests.test_shop_panel import FakeCallback

    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    stack = _stack(tmp_path, price=0)
    try:
        sent: list = []
        edited: list = []

        async def _send_message(**kwargs):
            sent.append(dict(kwargs))
            return SimpleNamespace(message_id=2000 + len(sent))

        async def _edit_message_text(**kwargs):
            edited.append(dict(kwargs))
            return True

        stack.bot.send_message = _send_message
        stack.bot.edit_message_text = _edit_message_text
        panel_handler.setup_shop_panel(stack.service)
        shop_votes_handler.setup_shop_votes(intake=stack.intake,
                                            lifecycle=None)
        monkeypatch.setattr(hot, "_cache", _GateCache())
        router = _router(bot=stack.bot)
        ctx = ToolContext(
            SHOP_CHAT,
            "Бот, предложи сделать тебя добрее и ироничнее на голосование",
            bot=stack.bot, user_id=BUYER)
        # The model supplies only semantic parameters; forged price/chat/user
        # fields do not reach the order/payment boundary.
        out = json.loads(await router.dispatch(
            "shop_service_request",
            {"service_id": "personality_vote",
             "description": "добрее и ироничнее",
             "price_xtr": 999, "chat_id": OTHER_CHAT,
             "user_id": 999},
            ctx))
        assert out["status"] == "handled", out
        assert out["effects_applied"] is False
        session = panel_handler._sessions.get(SHOP_CHAT, BUYER)
        assert session is not None
        assert session.product_key is ProductKey.PERSONALITY_VOTE
        assert session.stage == "intake_preview"
        assert session.intake_session_id
        stored = stack.intake._store.session(session.intake_session_id)
        preview = dict(stored.preview or {})
        assert preview["material"]["proposal"] == "добрее и ироничнее"
        assert int(preview.get("price_xtr") or 0) == 0
        fingerprint = str(preview.get("fingerprint") or "")
        assert fingerprint
        # The capability handler never creates an order/invoice/vote itself.
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert sent and "sp:ic:" in str(sent[-1])
        # Explicit user confirmation creates the canonical free authorized
        # order (no invoice); home preview alone never did.
        from tests.test_shop_panel import FakeMessage
        confirm = FakeCallback(
            f"sp:ic:{session.token}:{fingerprint}", user_id=BUYER,
            chat_id=SHOP_CHAT, bot=stack.bot,
            message=FakeMessage(
                user_id=BUYER, chat_id=SHOP_CHAT, bot=stack.bot,
                message_id=session.session_message_id or 2000))
        await panel_handler.shop_panel_callback(confirm)
        orders = stack.orders.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].product_key is ProductKey.PERSONALITY_VOTE
        assert orders[0].quote.terms["params"]["proposal_ref"] == \
            session.intake_session_id
        assert stack.bot.invoices == []
    finally:
        panel_handler._panel_service = None
        panel_handler._sessions = panel.SessionStore()
        panel_handler.reset_shop_panel_state()
        shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
        _close(stack)


# ── B5: durable media artifacts / active references ─────────────────────────

@pytest.mark.asyncio
async def test_b5_active_reference_survives_prune_other_chats_and_restart(
        monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setenv("MEDIA_ARTIFACT_KEEP", "2")
    active = await media_artifacts.persist_bytes_async(
        CHAT, PNG, filename="active.png", mime="image/png")
    assert media_artifacts.track_reference(
        active.asset_id, CHAT, ref_kind="obligation", ref_id="ob1_live")
    # >500 new artifacts across chats must not evict the active one.
    for i in range(510):
        await media_artifacts.persist_bytes_async(
            CHAT if i % 2 else OTHER_CHAT,
            f"other-{i}".encode(), filename=f"{i}.png", mime="image/png")
    # Normal image-generation retention sweep touches only its own root files.
    from services import image_generation as ig
    root = Path(tmp_path / "artifacts")
    for i in range(20):
        (root / f"art_dummy{i}@1.png").write_bytes(b"x")
    ig._prune_artifacts(root)
    # Simulate restart: no in-memory cache exists, reload from disk+sidecar.
    loaded = media_artifacts.load_artifact(active.asset_id, chat_id=CHAT)
    assert loaded is not None
    assert loaded.path.read_bytes() == PNG
    assert media_artifacts.load_artifact(active.asset_id,
                                         chat_id=OTHER_CHAT) is None
    assert media_artifacts.active_references(active.asset_id)
    # Unreferenced artifacts are bounded by keep=2, not growing to 510.
    unreferenced = [p for p in media_artifacts.media_dir().glob("med_*")
                    if p.name.split("@", 1)[0] != active.asset_id]
    assert len(unreferenced) <= 2
    # Release -> unreferenced cleanup removes it; bytes disappear.
    assert media_artifacts.release_reference(
        active.asset_id, CHAT, ref_kind="obligation", ref_id="ob1_live")
    removed = await media_artifacts.cleanup_unreferenced(keep=0)
    assert active.asset_id in removed
    assert media_artifacts.load_artifact(active.asset_id, chat_id=CHAT) is None


@pytest.mark.asyncio
async def test_b5_active_durable_obligation_row_protects_artifact(
        monkeypatch, tmp_path):
    from services.database import DatabaseService
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    db = DatabaseService(str(tmp_path / "media-refs.db"))
    await db.initialize()
    try:
        artifact = await media_artifacts.persist_bytes_async(
            CHAT, PNG, filename="obligation.png", mime="image/png")
        await db.db.execute(
            "INSERT INTO action_directives (directive_id, owner_user_id, "
            "chat_id, scope_key, state, steps_json, created_at, updated_at, "
            "idempotency_key) VALUES (?,?,?,?,?,?,?,?,?)",
            ("dir-1", USER, CHAT, "chat:1", "active",
             json.dumps({"steps": [{"action": "loop", "tools": [
                 "send_media"],
                 "arguments": {"media": artifact.asset_id}}]}),
             100, 100, "idem-1"))
        await db.db.commit()
        for i in range(10):
            await media_artifacts.persist_bytes_async(
                CHAT, f"fresh-{i}".encode(), filename=f"{i}.png",
                mime="image/png", db=db)
        removed = await media_artifacts.prune_artifacts(db=db, keep=0)
        assert artifact.asset_id not in removed
        assert media_artifacts.load_artifact(
            artifact.asset_id, chat_id=CHAT) is not None
        await db.db.execute(
            "UPDATE action_directives SET state='completed' "
            "WHERE directive_id='dir-1'")
        await db.db.commit()
        removed2 = await media_artifacts.prune_artifacts(db=db, keep=0)
        assert artifact.asset_id in removed2
        assert media_artifacts.load_artifact(
            artifact.asset_id, chat_id=CHAT) is None
    finally:
        await db.close()


def _reset_f1_panel_and_effects():
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from services import shop_panel as panel
    from services import shop_moderation_effect as moderation_effect
    from services import shop_personality_effect as personality_effect
    from services import shop_task_effect as task_effect
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    personality_effect.set_default_effect(None)
    task_effect.set_default_effect(None)
    moderation_effect.set_default_effect(None)


async def _f1_active_order(stack, service_id):
    from services.shop_catalog import ProductKey
    from tests.test_shop_panel import CHAT as SHOP_CHAT, BUYER, NOW
    if service_id == "personality":
        product = ProductKey.PERSONALITY
        kwargs = {"duration_seconds": 30 * 86400,
                  "target": {"chat_id": SHOP_CHAT, "text": "Пират"}}
    elif service_id == "task":
        product = ProductKey.TASK
        kwargs = {"target": {"chat_id": SHOP_CHAT, "text": "Обед"}}
    elif service_id == "moderation":
        product = ProductKey.MODERATION
        kwargs = {"duration_seconds": 3600,
                  "target": {"capability": "mute", "action": "mute",
                             "duration_seconds": 3600,
                             "target_user_id": 5005,
                             "target_username": "u5005"}}
    else:
        raise AssertionError(service_id)
    result = await stack.service.start_purchase(
        product, user_id=BUYER, chat_id=SHOP_CHAT, **kwargs)
    order = stack.orders.start_execution(
        result.order.order_id, expected_version=result.order.version,
        idempotency_key=f"f1-exec-{service_id}", now=NOW)
    return stack.orders.mark_delivered(
        order.order_id, expected_version=order.version,
        idempotency_key=f"f1-deliver-{service_id}",
        execution_ref=f"directive:{order.order_id}", now=NOW)


@pytest.mark.asyncio
@pytest.mark.parametrize("service_id",
                         ["avatar", "personality_vote", "image_generation"])
async def test_f1_tool_cancel_non_session_products_never_start_checkout(
        service_id):
    from services.shop_catalog import ProductKey
    from services.shop_execution import ShopEffectRegistry
    from tests.test_shop_panel import (
        BUYER, CHAT as SHOP_CHAT, add_effect, make_stack, settings_values,
        setup,
    )

    _reset_f1_panel_and_effects()
    effects = ShopEffectRegistry()
    for product in (ProductKey.AVATAR, ProductKey.PERSONALITY_VOTE,
                    ProductKey.IMAGE_GENERATION):
        add_effect(effects, product)
    stack = setup(make_stack(effects=effects, values=settings_values()))
    try:
        stack.bot.sent = []
        stack.bot.edited = []
        queue_before = list(stack.queue.orders)
        router = _router(bot=stack.bot)
        ctx = _ctx(bot=stack.bot, query="Бот, останови эту услугу",
                   chat_id=SHOP_CHAT, user_id=BUYER)
        out = json.loads(await router.dispatch(
            "shop_service_request",
            {"service_id": service_id, "service_action": "cancel"}, ctx))
        assert out["status"] == "handled", out
        assert out["service_id"] == service_id
        assert out["service_action"] == "cancel"
        assert out["effects_applied"] is False
        assert out["checkout_summary"] == ""
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert stack.queue.orders == queue_before
        from handlers import shop_panel as panel_handler
        assert panel_handler._sessions.get(SHOP_CHAT, BUYER) is None
        assert stack.bot.sent
        assert "нечего" in str(stack.bot.sent[-1].get("text") or "").lower()
    finally:
        _reset_f1_panel_and_effects()


@pytest.mark.asyncio
@pytest.mark.parametrize("service_id", ["personality", "task", "moderation"])
async def test_f1_tool_cancel_active_service_uses_canonical_effect(service_id):
    from services import shop_moderation_effect as moderation_effect
    from services import shop_personality_effect as personality_effect
    from services import shop_task_effect as task_effect
    from services import shop_panel as panel
    from services.shop_catalog import ProductKey
    from services.shop_execution import ShopEffectRegistry
    from services.shop_orders import ACTIVE_SESSION_CANCELLED_REASON
    from tests.test_shop_panel import (
        BUYER, CHAT as SHOP_CHAT, FakeEffect, _free_personality_values,
        add_effect, make_stack, setup,
    )

    _reset_f1_panel_and_effects()
    effects = ShopEffectRegistry()
    for product in (ProductKey.PERSONALITY, ProductKey.TASK,
                    ProductKey.MODERATION):
        add_effect(effects, product)
    values = _free_personality_values()
    values["shop.products.task.price_xtr"] = 0
    values["shop.products.moderation.price_xtr"] = 0
    stack = setup(make_stack(effects=effects, values=values))
    fake = FakeEffect(live=True)
    if service_id == "personality":
        personality_effect.set_default_effect(fake)
    elif service_id == "task":
        task_effect.set_default_effect(fake)
    else:
        moderation_effect.set_default_effect(fake)
    try:
        order = await _f1_active_order(stack, service_id)
        stack.bot.sent = []
        stack.bot.edited = []
        queue_before = list(stack.queue.orders)
        orders_before = len(stack.store.list_by_user(BUYER))
        router = _router(bot=stack.bot)
        ctx = _ctx(bot=stack.bot, query="Бот, останови эту услугу",
                   chat_id=SHOP_CHAT, user_id=BUYER)
        out = json.loads(await router.dispatch(
            "shop_service_request",
            {"service_id": service_id, "service_action": "cancel"}, ctx))
        assert out["status"] == "handled", out
        assert out["service_id"] == service_id
        assert out["service_action"] == "cancel"
        assert out["effects_applied"] is False
        assert out["checkout_summary"] == ""
        assert len(fake.calls) == 1
        called_order, kwargs = fake.calls[0]
        assert called_order.order_id == order.order_id
        assert kwargs["actor_user_id"] == BUYER
        assert kwargs["reason"] == ACTIVE_SESSION_CANCELLED_REASON
        stored = stack.store.get(order.order_id)
        assert panel.is_cancelled_session(stored) is True
        assert panel.is_active(stored) is False
        assert len(stack.store.list_by_user(BUYER)) == orders_before
        assert stack.bot.invoices == []
        assert stack.queue.orders == queue_before
        from handlers import shop_panel as panel_handler
        assert panel_handler._sessions.get(SHOP_CHAT, BUYER) is None
        assert stack.bot.sent
        assert "остановлен" in str(
            stack.bot.sent[-1].get("text") or "").lower()
    finally:
        _reset_f1_panel_and_effects()


@pytest.mark.asyncio
async def test_f1_tool_cancel_respects_ownership():
    from services import shop_personality_effect as personality_effect
    from services import shop_panel as panel
    from services.shop_catalog import ProductKey
    from services.shop_execution import ShopEffectRegistry
    from tests.test_shop_panel import (
        BUYER, CHAT as SHOP_CHAT, OTHER, NOW, FakeEffect,
        _free_personality_values, add_effect, make_stack, setup,
    )

    _reset_f1_panel_and_effects()
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY)
    stack = setup(make_stack(effects=effects,
                             values=_free_personality_values()))
    fake = FakeEffect(live=True)
    personality_effect.set_default_effect(fake)
    try:
        result = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=OTHER, chat_id=SHOP_CHAT,
            duration_seconds=30 * 86400,
            target={"chat_id": SHOP_CHAT, "text": "Пират"})
        foreign_order = stack.orders.start_execution(
            result.order.order_id, expected_version=result.order.version,
            idempotency_key="f1-foreign-exec", now=NOW)
        foreign_order = stack.orders.mark_delivered(
            foreign_order.order_id, expected_version=foreign_order.version,
            idempotency_key="f1-foreign-deliver",
            execution_ref=f"directive:{foreign_order.order_id}", now=NOW)
        stack.bot.sent = []
        stack.bot.edited = []
        queue_before = list(stack.queue.orders)
        router = _router(bot=stack.bot)
        ctx = _ctx(bot=stack.bot, query="Бот, останови смену личности",
                   chat_id=SHOP_CHAT, user_id=BUYER)
        out = json.loads(await router.dispatch(
            "shop_service_request",
            {"service_id": "personality", "service_action": "cancel"}, ctx))
        assert out["status"] == "handled", out
        assert out["service_action"] == "cancel"
        assert out["effects_applied"] is False
        assert fake.calls == []
        stored = stack.store.get(foreign_order.order_id)
        assert panel.is_active(stored) is True
        assert len(stack.store.list_by_user(BUYER)) == 0
        assert stack.bot.invoices == []
        assert stack.queue.orders == queue_before
        assert "нет" in str(stack.bot.sent[-1].get("text") or "").lower()
    finally:
        _reset_f1_panel_and_effects()


@pytest.mark.asyncio
async def test_f1_adaptive_tool_route_cancel_uses_canonical_seam(
        monkeypatch, tmp_path):
    from services import shop_personality_effect as personality_effect
    from services import shop_panel as panel
    from services.shop_catalog import ProductKey
    from services.shop_execution import ShopEffectRegistry
    from tests.test_shop_panel import (
        BUYER, CHAT as SHOP_CHAT, NOW, FakeEffect, _free_personality_values,
        add_effect, make_stack, settings_values, setup,
    )

    monkeypatch.setattr(hot, "_cache", _CfgCache())
    schema = next(t for t in tool_schemas.TOOL_CALLING_TOOLS
                  if t["function"]["name"] == "shop_service_request")

    class _OrchLLM:
        def __init__(self, service_id):
            self.service_id = service_id
            self.calls = []

        async def generate(self, messages, **kwargs):
            self.calls.append(messages)
            if len(self.calls) == 1:
                return json.dumps({
                    "action": "call_tool", "tool": "shop_service_request",
                    "arguments": {"service_id": self.service_id,
                                  "service_action": "cancel"},
                    "reason": "stop_service", "evidence_goal": "stop"},
                    ensure_ascii=False)
            return json.dumps({"action": "finish", "reason": "done"},
                              ensure_ascii=False)

        async def generate_chat(self, messages, **kwargs):
            return LLMChatResult(content="итог", tool_calls=None,
                                 finish_reason="stop")

    # 1) Inactive non-session avatar cancel through the adaptive tool path:
    # honest refusal, no draft/order/invoice.
    _reset_f1_panel_and_effects()
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.AVATAR)
    stack = setup(make_stack(effects=effects, values=settings_values()))
    try:
        stack.bot.sent = []
        queue_before = list(stack.queue.orders)
        router = _router(bot=stack.bot)
        plan = l1.normalize_l1_plan({
            "action": "reply",
            "capabilities_needed": ["shop_service_request"]})
        llm = _OrchLLM("avatar")
        await dx.run_tool_phase(
            plan=plan, router=router,
            ctx=_ctx(bot=stack.bot, query="Бот, останови смену аватара",
                     chat_id=SHOP_CHAT, user_id=BUYER),
            query="Бот, останови смену аватара", chat_id=SHOP_CHAT,
            correlation_id="f1-adaptive-avatar", llm=llm,
            tool_schemas=[schema], emit_trace=False)
        assert llm.calls, "adaptive tool route was not invoked"
        from handlers import shop_panel as panel_handler
        assert panel_handler._sessions.get(SHOP_CHAT, BUYER) is None
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert stack.queue.orders == queue_before
        assert "нечего" in str(stack.bot.sent[-1].get("text") or "").lower()
    finally:
        _reset_f1_panel_and_effects()

    # 2) Active delivered personality cancel through the same adaptive path:
    # the canonical effect seam stops it; no new draft/order/invoice.
    _reset_f1_panel_and_effects()
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY)
    stack = setup(make_stack(effects=effects,
                             values=_free_personality_values()))
    fake = FakeEffect(live=True)
    personality_effect.set_default_effect(fake)
    try:
        result = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=SHOP_CHAT,
            duration_seconds=30 * 86400,
            target={"chat_id": SHOP_CHAT, "text": "Пират"})
        order = stack.orders.start_execution(
            result.order.order_id, expected_version=result.order.version,
            idempotency_key="f1-adapt-exec", now=NOW)
        order = stack.orders.mark_delivered(
            order.order_id, expected_version=order.version,
            idempotency_key="f1-adapt-deliver",
            execution_ref=f"directive:{order.order_id}", now=NOW)
        stack.bot.sent = []
        queue_before = list(stack.queue.orders)
        orders_before = len(stack.store.list_by_user(BUYER))
        router = _router(bot=stack.bot)
        plan = l1.normalize_l1_plan({
            "action": "reply",
            "capabilities_needed": ["shop_service_request"]})
        llm = _OrchLLM("personality")
        await dx.run_tool_phase(
            plan=plan, router=router,
            ctx=_ctx(bot=stack.bot, query="Бот, останови смену личности",
                     chat_id=SHOP_CHAT, user_id=BUYER),
            query="Бот, останови смену личности", chat_id=SHOP_CHAT,
            correlation_id="f1-adaptive-personality", llm=llm,
            tool_schemas=[schema], emit_trace=False)
        assert llm.calls, "adaptive tool route was not invoked"
        assert len(fake.calls) == 1
        assert fake.calls[0][0].order_id == order.order_id
        assert panel.is_cancelled_session(
            stack.store.get(order.order_id)) is True
        assert len(stack.store.list_by_user(BUYER)) == orders_before
        assert stack.bot.invoices == []
        assert stack.queue.orders == queue_before
        assert "остановлен" in str(
            stack.bot.sent[-1].get("text") or "").lower()
    finally:
        _reset_f1_panel_and_effects()


@pytest.mark.asyncio
async def test_b5_real_ar1_tokens_in_active_rows_survive_prune_and_restart(
        monkeypatch, tmp_path):
    from services import action_runtime as ar
    from services.database import DatabaseService

    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    db_path = str(tmp_path / "media-refs-ar1.db")
    arms: dict = {}
    for label in ("directive", "task", "obligation"):
        arms[label] = await media_artifacts.persist_bytes_async(
            CHAT, PNG + label.encode(), filename=f"{label}.png",
            mime="image/png")
    future = time.time() + 86400 * 365
    tokens = {
        label: ar.encode_ref_token(ar.ArtifactRef(
            ref_id=artifact.asset_id, chat_scope=CHAT, origin=artifact.kind,
            producer="media_store", expires_at=future,
            sha256=artifact.sha256))
        for label, artifact in arms.items()
    }
    db = DatabaseService(db_path)
    await db.initialize()
    try:
        await db.db.execute(
            "INSERT INTO action_directives (directive_id, owner_user_id, "
            "chat_id, scope_key, state, steps_json, created_at, updated_at, "
            "idempotency_key) VALUES (?,?,?,?,?,?,?,?,?)",
            ("dir-ar1", USER, CHAT, "chat:1", "active",
             json.dumps({"steps": [{"action": "loop", "tools": [
                 "send_media"], "arguments": {
                     "media": tokens["directive"]}}]}),
             100, 100, "idem-ar1"))
        await db.db.execute(
            "INSERT INTO task_jobs (job_id, owner, kind, payload, status, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            ("job-ar1", "owner", "media", json.dumps(
                {"media_ref": tokens["task"]}), "running", 100, 100))
        await db.db.execute(
            "INSERT INTO obligation_effects (effect_key, obligation_id, "
            "logical_run_key, effect_kind, desired_json, state, created_at, "
            "updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("eff-ar1", "dir-ar1", "run-ar1", "send_media",
             json.dumps({"ref": tokens["obligation"]}), "pending", 100, 100))
        await db.db.commit()
        # >500 newer artifacts across chats must not evict token-referenced
        # ones; persistence prunes through the same db-aware retention path.
        for i in range(510):
            await media_artifacts.persist_bytes_async(
                CHAT if i % 2 else OTHER_CHAT,
                f"noise-{i}".encode(), filename=f"{i}.png",
                mime="image/png", db=db)
        for label, artifact in arms.items():
            assert artifact.path.exists(), label
        # Foreign chat, expired and cross-chat-scoped tokens must not protect.
        foreign = await media_artifacts.persist_bytes_async(
            OTHER_CHAT, PNG + b"foreign", filename="foreign.png",
            mime="image/png", db=db)
        expired = await media_artifacts.persist_bytes_async(
            CHAT, PNG + b"expired", filename="expired.png", mime="image/png",
            db=db)
        foreign_token = ar.encode_ref_token(ar.ArtifactRef(
            ref_id=foreign.asset_id, chat_scope=OTHER_CHAT,
            origin=foreign.kind, producer="media_store", expires_at=future,
            sha256=foreign.sha256))
        expired_token = ar.encode_ref_token(ar.ArtifactRef(
            ref_id=expired.asset_id, chat_scope=CHAT, origin=expired.kind,
            producer="media_store", expires_at=time.time() - 60,
            sha256=expired.sha256))
        cross_chat_token = ar.encode_ref_token(ar.ArtifactRef(
            ref_id=arms["directive"].asset_id, chat_scope=OTHER_CHAT,
            origin=arms["directive"].kind, producer="media_store",
            expires_at=future, sha256=arms["directive"].sha256))
        await db.db.execute(
            "UPDATE action_directives SET steps_json=? "
            "WHERE directive_id='dir-ar1'",
            (json.dumps({"steps": [{"action": "loop", "tools": [
                "send_media"], "arguments": {
                    "media": tokens["directive"],
                    "foreign": foreign_token,
                    "cross": cross_chat_token,
                    "expired": expired_token}}]}),))
        await db.db.execute(
            "INSERT INTO task_jobs (job_id, owner, kind, payload, status, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            ("job-decoy", "owner", "media", json.dumps(
                {"cross": cross_chat_token,
                 "expired": expired_token}), "running", 100, 100))
        await db.db.commit()
        # Reopen the DB and clear any in-process state to model a restart.
        await db.close()
        restarted = DatabaseService(db_path)
        await restarted.initialize()
        try:
            removed = await media_artifacts.prune_artifacts(
                db=restarted, keep=0, now=time.time() + 86400 * 30)
            for label, artifact in arms.items():
                assert artifact.asset_id not in removed, label
                assert artifact.path.exists(), label
                loaded = media_artifacts.load_artifact(
                    artifact.asset_id, chat_id=CHAT)
                assert loaded is not None, label
                assert loaded.path.read_bytes() == (
                    PNG + label.encode()), label
            assert foreign.asset_id in removed
            assert expired.asset_id in removed
            remaining = [
                p.name.split("@", 1)[0]
                for p in media_artifacts.media_dir().glob("med_*")
                if not p.name.endswith((".json", ".tmp"))]
            assert set(remaining) == {
                item.asset_id for item in arms.values()}
            # Terminal state removes the last protection (0 remaining rows).
            await restarted.db.execute(
                "UPDATE action_directives SET state='completed' "
                "WHERE directive_id='dir-ar1'")
            await restarted.db.execute(
                "UPDATE task_jobs SET status='completed' "
                "WHERE job_id IN ('job-ar1','job-decoy')")
            await restarted.db.execute(
                "UPDATE obligation_effects SET state='applied' "
                "WHERE effect_key='eff-ar1'")
            await restarted.db.commit()
            removed2 = await media_artifacts.prune_artifacts(
                db=restarted, keep=0, now=time.time() + 86400 * 30)
            assert set(item.asset_id for item in arms.values()) <= set(
                removed2)
            for artifact in arms.values():
                assert media_artifacts.load_artifact(
                    artifact.asset_id, chat_id=CHAT) is None
        finally:
            await restarted.close()
    finally:
        try:
            await db.close()
        except Exception:
            pass


@pytest.mark.asyncio
async def test_b5_literal_fallback_respects_row_chat_scope(
        monkeypatch, tmp_path):
    from services.database import DatabaseService
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    artifact = await media_artifacts.persist_bytes_async(
        CHAT, PNG, filename="scoped.png", mime="image/png")
    db = DatabaseService(str(tmp_path / "literal-scope.db"))
    await db.initialize()
    try:
        await db.db.execute(
            "INSERT INTO action_directives (directive_id, owner_user_id, "
            "chat_id, scope_key, state, steps_json, created_at, updated_at, "
            "idempotency_key) VALUES (?,?,?,?,?,?,?,?,?)",
            ("dir-other", USER, OTHER_CHAT, "chat:2", "active",
             json.dumps({"asset": artifact.asset_id}), 100, 100, "idem-2"))
        await db.db.commit()
        removed = await media_artifacts.prune_artifacts(db=db, keep=0)
        assert artifact.asset_id in removed
        assert media_artifacts.load_artifact(
            artifact.asset_id, chat_id=CHAT) is None
    finally:
        await db.close()


# ── B6: isolated virtual Telegram media boundary used by the simulator ──────

@pytest.mark.asyncio
async def test_b6_virtual_sim_media_boundary_records_and_downloads(tmp_path):
    from aiogram import Bot
    from aiogram.types import FSInputFile
    from tests.support.virtual_telegram_sim import VirtualTelegramSession

    session = VirtualTelegramSession(
        chat_id=CHAT, owner_id=USER, member_count=2, strict=True)
    bot = Bot("42:B6-SIMULATED-TOKEN", session=session)
    source = tmp_path / "source.png"
    source.write_bytes(PNG)
    sent = await bot.send_photo(CHAT, FSInputFile(str(source)),
                                caption="simulated")
    assert sent.message_id
    assert len(session.media_sent) == 1
    assert session.media_sent[0]["kind"] == "photo"
    assert session.media_sent[0]["size"] == len(PNG)
    assert session.media_sent[0]["sha256"] == __import__("hashlib").sha256(
        PNG).hexdigest()
    session.register_file("fid-b6", b"telegram-file-bytes",
                          file_path="photos/b6.png", mime="image/png")
    tg_file = await bot.get_file("fid-b6")
    assert tg_file.file_path == "photos/b6.png"
    destination = tmp_path / "downloaded.bin"
    await bot.download_file(tg_file.file_path, destination=destination)
    assert destination.read_bytes() == b"telegram-file-bytes"
