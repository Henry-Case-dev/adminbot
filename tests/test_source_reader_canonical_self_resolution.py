"""SELF-DIAG-SOURCE-READER-INCIDENT-01: canonical self-repo resolution.

Live 2.58.293 turn (test chat, 2026-12-02): the capability fix dispatched
``read_source_code`` correctly, but the model-supplied ``repo`` argument was
not the canonical identity, so ``GitHubProvider`` ran a remote
``GET /repos/{owner}/{repo}`` -> 404 (no token).  A stale
``.deploy/release.json`` (2.58.275) also made the canonical identity look like
``running_unverified``/``deployed_matches_checkout=False`` although the
checkout HEAD was the deployed 2.58.293 tree.

These tests use a real local git checkout and the real ``SourceReader`` /
``ToolRouter`` entrypoint.  The remote provider is a deterministic stub that
records calls, so ``0 network calls`` is an observable property, not a mock of
the target behavior.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from config.settings import APP_VERSION, settings
from services import deploy_identity as di
from services import diagnostic_policy as diag
from services import hot_config as hot
from services import source_reader as sr
from services import tool_schemas
from services.tool_router import ToolContext, ToolDeps, ToolRouter

REPO = sr.DEFAULT_REPO_ORIGIN
MARKER = "IMAGE_GENERATION_MARKER"
STALE_VERSION = "0.0.0-stale"
GIT = shutil.which("git")
requires_git = pytest.mark.skipif(GIT is None, reason="git is unavailable")


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    monkeypatch.setattr(type(settings), "SOURCE_READ_ENABLED", True)
    monkeypatch.setattr(type(settings), "SOURCE_READ_GITHUB_TOKEN", "")
    monkeypatch.setattr(type(settings), "SELF_DIAG_LOCAL_REPO_ROOT", "")
    monkeypatch.setattr(hot, "get", lambda key, default=None: default)
    monkeypatch.setattr(sr, "_REPO_ORIGIN_LAST", None)
    monkeypatch.setattr(sr, "local_snapshot_root", lambda: "")
    monkeypatch.delenv("ADMINBOT_DEPLOYED_SHA", raising=False)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, text=True, timeout=30)


def _repo(tmp_path: Path) -> tuple[Path, str, str]:
    """Real local checkout with a service file and a STALE deploy manifest.

    Returns ``(root, checkout_sha, previous_sha)``; the manifest points at the
    real previous commit, so it is provably stale rather than a foreign SHA.
    """
    root = tmp_path / "app"
    (root / "services").mkdir(parents=True)
    (root / "config").mkdir()
    (root / "services" / "image_generation.py").write_text(
        f"def image_generation():\n    return {MARKER!r}\n", encoding="utf-8")
    (root / "config" / "settings.py").write_text(
        f"APP_VERSION = {STALE_VERSION!r}\n", encoding="utf-8")
    _git(root, "init", "-q", "-b", "release/2.58.293")
    _git(root, "config", "user.email", "tests@example.invalid")
    _git(root, "config", "user.name", "Source Reader Tests")
    _git(root, "remote", "add", "origin",
         "https://github.com/Henry-Case-dev/adminbot.git")
    _git(root, "add", "services/image_generation.py", "config/settings.py")
    _git(root, "commit", "-q", "-m", f"{STALE_VERSION} previous release")
    previous = _git(root, "rev-parse", "HEAD").stdout.strip()
    (root / "config" / "settings.py").write_text(
        f"APP_VERSION = {APP_VERSION!r}\n", encoding="utf-8")
    _git(root, "add", "config/settings.py")
    _git(root, "commit", "-q", "-m", f"{APP_VERSION} checkout")
    sha = _git(root, "rev-parse", "HEAD").stdout.strip()
    assert previous != sha
    (root / ".deploy").mkdir()
    (root / ".deploy" / "release.json").write_text(json.dumps({
        "schema": 1,
        "deployed_sha": previous,
        "deployed_at": "2020-01-01T00:00:00Z",
        "version": STALE_VERSION,
        "effect": "deploy",
    }), encoding="utf-8")
    return root, sha, previous


def _identity(root: Path, sha: str) -> dict:
    """Real collector output for the checkout, with a running process."""
    started = datetime.now(timezone.utc) + timedelta(seconds=1)
    return di.collect_identity(root, process_started_at=started)


def _reader(root: Path, identity: dict, stub) -> sr.SourceReader:
    record = sr.resolve_local_source(
        runtime_root=root, configured_root="", repo_origin=REPO,
        identity_reader=lambda _root: identity)
    provider = sr.LocalSnapshotProvider(
        root, repo_origin=REPO, identity_reader=lambda _root: identity,
        source=record)
    return sr.SourceReader(provider=stub, local_provider=provider,
                           repo_origin=REPO)


class _StubGitHub:
    """Deterministic remote provider: records every call, no network."""

    name = sr.PROVIDER_GITHUB
    uses_auth = False
    network_calls = 0

    def __init__(self, *, found: bool = True) -> None:
        self.found = found
        self.calls: list[str] = []

    async def search_repos(self, query, *, limit=5):
        self.calls.append("search")
        return []

    async def resolve_repo(self, owner, repo):
        self.calls.append("resolve_repo")
        if not self.found:
            return None
        return sr.RepoInfo(owner=owner, name=repo, default_branch="main")

    async def resolve_commit(self, repo, ref):
        self.calls.append("resolve_commit")
        return None

    async def list_tree(self, repo, commit):
        self.calls.append("list_tree")
        return None

    async def read_file(self, repo, commit, path, *, blob_sha=""):
        self.calls.append("read_file")
        return None


def _ctx(*, diag: bool = True, query: str = "Бот, посмотри свой код") -> ToolContext:
    ctx = ToolContext(-1000000000000, query, user_id=1)
    if diag:
        ctx.diagnostic_research = {
            "target": "self", "repo": REPO, "ref": "",
            "ref_source": "running_checkout", "deployed_sha": None,
            "checkout_sha": None, "deployed_matches_checkout": None,
            "local_source_verification": "verified_deployed", "dirty": False,
            "conflict": [], "identity_error": "", "note": "",
        }
    return ctx


def _router(reader: sr.SourceReader) -> ToolRouter:
    return ToolRouter(ToolDeps(search=None, memory=None, aliases=None,
                               source_reader=reader))


async def _read(router, ctx, arguments):
    raw = await router._read_source_code(arguments, ctx)
    return json.loads(raw)


# ── (a) own-code request without repo: local provider, 0 network ────────────

@requires_git
@pytest.mark.asyncio
async def test_own_code_without_repo_argument_reads_local_head(tmp_path):
    root, sha, _previous = _repo(tmp_path)
    identity = _identity(root, sha)
    stub = _StubGitHub()
    router = _router(_reader(root, identity, stub))
    ctx = _ctx(query="Бот, посмотри свой код: как устроен сервис "
                     "image_generation?")

    payload = await _read(router, ctx, {
        "operation": "read", "path": "services/image_generation.py",
        "follow": False})

    assert payload["status"] == sr.STATUS_OK, payload
    assert payload["verified"] is True
    assert payload["provider"] == sr.PROVIDER_LOCAL
    assert payload["repo"] == REPO
    assert payload["commit"] == sha
    assert payload["network_calls"] == 0
    assert stub.calls == []
    assert MARKER in payload["snippet"]
    assert payload["line_range"] == [1, 2]
    assert payload["repo_resolution"]["match"] == "self_canonical"


# ── (b) every loose form of the canonical repo resolves locally ─────────────

@requires_git
@pytest.mark.asyncio
@pytest.mark.parametrize("repo_form,path", [
    ("adminbot", "services/image_generation.py"),
    ("Henry-Case-dev/adminbot", "services/image_generation.py"),
    ("https://github.com/Henry-Case-dev/adminbot", "services/image_generation.py"),
    ("github.com/Henry-Case-dev/adminbot", "services/image_generation.py"),
    ("https://github.com/Henry-Case-dev/adminbot/blob/main/services/"
     "image_generation.py", ""),
    ("Henry-Case-dev/adminbot/services/image_generation.py", ""),
    ("services/image_generation.py", ""),
    ("image_generation", ""),
])
async def test_canonical_repo_forms_use_local_snapshot(tmp_path, repo_form,
                                                      path):
    root, sha, _previous = _repo(tmp_path)
    identity = _identity(root, sha)
    stub = _StubGitHub()
    router = _router(_reader(root, identity, stub))
    args = {"operation": "read", "repo": repo_form, "follow": False}
    if path:
        args["path"] = path

    payload = await _read(router, _ctx(), args)

    assert payload["status"] == sr.STATUS_OK, (repo_form, payload)
    assert payload["provider"] == sr.PROVIDER_LOCAL, repo_form
    assert payload["repo"] == REPO
    assert payload["commit"] == sha
    assert payload["network_calls"] == 0
    assert stub.calls == []
    assert MARKER in payload["snippet"]


@requires_git
@pytest.mark.asyncio
async def test_canonical_url_without_diagnostic_target_still_reads_local(
        tmp_path):
    root, sha, _previous = _repo(tmp_path)
    identity = _identity(root, sha)
    stub = _StubGitHub()
    router = _router(_reader(root, identity, stub))

    payload = await _read(router, _ctx(diag=False), {
        "operation": "read",
        "url": "https://github.com/Henry-Case-dev/adminbot/blob/main/"
               "services/image_generation.py",
        "follow": False})

    assert payload["status"] == sr.STATUS_OK, payload
    assert payload["provider"] == sr.PROVIDER_LOCAL
    assert payload["network_calls"] == 0
    assert stub.calls == []


# ── (c) genuinely unknown external repo: typed failure, no fake excuse ──────

@requires_git
@pytest.mark.asyncio
async def test_unknown_external_repo_is_typed_not_a_bare_404(tmp_path):
    root, sha, _previous = _repo(tmp_path)
    identity = _identity(root, sha)
    stub = _StubGitHub(found=False)
    router = _router(_reader(root, identity, stub))

    payload = await _read(router, _ctx(diag=False), {
        "operation": "read", "repo": "acme/definitely-not-this-project",
        "path": "README.md", "follow": False})

    assert payload["status"] == sr.STATUS_ERROR
    assert payload["outcome"] == sr.OUTCOME_NOT_FOUND
    assert payload["error"] == sr.ERR_SOURCE_MISSING
    resolution = payload["repo_resolution"]
    assert resolution["match"] == "unknown_external"
    assert resolution["is_self"] is False
    assert resolution["requested"] == "acme/definitely-not-this-project"
    assert resolution["canonical_repo"] == REPO
    assert "not the canonical self-repository" in resolution["message"]
    assert stub.calls == ["resolve_repo"]


@requires_git
@pytest.mark.asyncio
async def test_unknown_bare_repo_argument_is_typed_without_remote_lookup(
        tmp_path):
    root, sha, _previous = _repo(tmp_path)
    identity = _identity(root, sha)
    stub = _StubGitHub(found=False)
    router = _router(_reader(root, identity, stub))

    payload = await _read(router, _ctx(diag=False), {
        "operation": "read", "repo": "definitely_not_this_project",
        "query": "как устроен сервис", "follow": False})

    assert payload["status"] == sr.STATUS_ERROR
    assert payload["outcome"] == sr.OUTCOME_NOT_FOUND
    resolution = payload["repo_resolution"]
    assert resolution["match"] == "unknown_external"
    assert resolution["form"] == "unparsed_repo_argument"
    assert "No remote lookup or own-code fallback" in resolution["message"]
    assert stub.calls == []


@requires_git
@pytest.mark.asyncio
async def test_self_target_retries_unknown_repo_with_canonical_identity(
        tmp_path):
    root, sha, _previous = _repo(tmp_path)
    identity = _identity(root, sha)
    stub = _StubGitHub(found=False)
    router = _router(_reader(root, identity, stub))

    payload = await _read(router, _ctx(diag=True), {
        "operation": "read", "repo": "acme/definitely-not-this-project",
        "path": "services/image_generation.py", "follow": False})

    assert payload["status"] == sr.STATUS_OK, payload
    assert payload["verified"] is True
    assert payload["provider"] == sr.PROVIDER_LOCAL
    assert payload["commit"] == sha
    assert stub.calls == ["resolve_repo"]
    retry = payload["canonical_retry"]
    assert retry["from"] == "acme/definitely-not-this-project"
    assert retry["to"] == REPO
    assert retry["reason"] == "self_target_repo_unresolved"
    assert retry["discarded_error"] == sr.ERR_SOURCE_MISSING
    assert payload["repo_resolution"]["match"] == "self_canonical_retry"


# ── (d) stale manifest is unknown, not a mismatch poisoning verification ────

@requires_git
def test_stale_manifest_is_unknown_and_running_checkout_is_verified(
        tmp_path, monkeypatch):
    root, sha, _previous = _repo(tmp_path)
    started = datetime.now(timezone.utc) + timedelta(seconds=1)

    record = di.collect_identity(root, process_started_at=started)

    assert record["manifest_stale"] is True
    assert record["manifest_stale_reason"] == "checkout_newer_than_manifest"
    assert record["deployed_sha"] is None
    assert record["checkout_sha"] == sha
    assert record["version_provenance"]["manifest"] == STALE_VERSION
    assert record["version_provenance"]["consistent"] is None
    assert record["code"] == "verified_running_checkout"
    assert record["reason"] == "manifest_stale"
    assert record["local_source_verification"] == "local_unverified"
    assert record["conflict"] == []

    monkeypatch.setattr(sr, "runtime_application_root", lambda: root)
    monkeypatch.setattr(sr, "_runtime_process_started_at", lambda: started)
    identity = sr.resolve_self_repo_identity()

    assert identity["source"] == "local"
    assert identity["checkout_sha"] == sha
    assert identity["deployed_sha"] is None
    assert identity["deployed_matches_checkout"] is None
    assert identity["verification"] == (
        sr.LOCAL_VERIFICATION_VERIFIED_RUNNING)
    assert identity["ref_source"] == "running_checkout"
    assert identity["version_verified"] is True
    assert identity["manifest_stale"] is True
    # F1: при неизвестном deployed SHA ни prompt-, ни tool-note не должны
    # утверждать совпадение deployed SHA с checkout.
    assert "deployed SHA совпадает" not in identity["source_note"]
    assert "не подтверждён" in identity["source_note"]
    assert identity["local_source_verification"] == "local_unverified"


@requires_git
def test_stale_manifest_with_unknown_version_is_not_verified(
        tmp_path, monkeypatch):
    """N6: неизвестная runtime-версия не считается совпадением."""
    root, _sha, _previous = _repo(tmp_path)
    started = datetime.now(timezone.utc) + timedelta(seconds=1)
    monkeypatch.setattr(di, "_runtime_app_version", lambda: None)

    record = di.collect_identity(root, process_started_at=started)

    assert record["manifest_stale"] is True
    assert record["deployed_sha"] is None
    assert record["version_provenance"]["runtime"] is None
    assert record["code"] == "local_unverified"
    assert record["reason"] == "manifest_stale"
    assert record["local_source_verification"] == "local_unverified"


@requires_git
@pytest.mark.asyncio
async def test_stale_manifest_tool_payload_never_claims_deployed_sha_match(
        tmp_path, monkeypatch):
    root, sha, _previous = _repo(tmp_path)
    started = datetime.now(timezone.utc) + timedelta(seconds=1)
    identity = di.collect_identity(root, process_started_at=started)
    assert identity["manifest_stale"] is True
    assert identity["deployed_sha"] is None
    stub = _StubGitHub()
    router = _router(_reader(root, identity, stub))

    monkeypatch.setattr(sr, "runtime_application_root", lambda: root)
    monkeypatch.setattr(sr, "_runtime_process_started_at", lambda: started)
    ctx = _ctx()
    ctx.diagnostic_research = sr.resolve_self_repo_identity()

    payload = await _read(router, ctx, {
        "operation": "read", "repo": REPO,
        "path": "services/image_generation.py", "follow": False})

    assert payload["status"] == sr.STATUS_OK, payload
    selection = payload["source_selection"]
    assert selection["verification"] == sr.LOCAL_VERIFICATION_VERIFIED_RUNNING
    assert selection["deployed_sha"] == ""
    assert selection["manifest_stale"] is True
    assert "deployed SHA совпадает" not in selection["note"]
    assert "не подтверждён" in selection["note"]
    diag = payload["repo_identity"]
    assert diag["deployed_sha"] is None
    assert diag["manifest_stale"] is True
    # N5: неизвестный deployed SHA не выдаётся за verified deployment.
    assert diag["local_source_verification"] != "verified_deployed"
    assert selection["identity"]["checkout_sha"] == sha


@requires_git
@pytest.mark.asyncio
async def test_fresh_manifest_with_equal_sha_keeps_match_wording(tmp_path):
    root, sha, _previous = _repo(tmp_path)
    (root / ".deploy" / "release.json").write_text(json.dumps({
        "schema": 1,
        "deployed_sha": sha,
        "deployed_at": "2020-01-01T00:00:00Z",
        "version": APP_VERSION,
        "effect": "deploy",
    }), encoding="utf-8")
    identity = _identity(root, sha)
    assert identity["manifest_stale"] is False
    assert identity["deployed_sha"] == sha
    stub = _StubGitHub()
    router = _router(_reader(root, identity, stub))

    payload = await _read(router, _ctx(), {
        "operation": "read", "repo": REPO,
        "path": "services/image_generation.py", "follow": False})

    assert payload["status"] == sr.STATUS_OK, payload
    selection = payload["source_selection"]
    assert selection["deployed_sha"] == sha
    assert selection["manifest_stale"] is False
    assert "deployed SHA совпадает с checkout" in selection["note"]


# ── (e) capability/announcement regression guard ───────────────────────────

@requires_git
@pytest.mark.asyncio
async def test_dispatch_entrypoint_returns_canonical_local_payload(
        tmp_path, monkeypatch):
    async def _allow(*args, **kwargs):
        return MagicMock(allowed=True, reason_code="allowed",
                         effect="allow", capability="",
                         action="read_source_code", role="project_owner",
                         matrix_role="global_admin", data_class="PUBLIC_TECH",
                         source="default")

    monkeypatch.setattr(diag, "check_tool_call", _allow)
    root, sha, _previous = _repo(tmp_path)
    identity = _identity(root, sha)
    stub = _StubGitHub()
    router = _router(_reader(root, identity, stub))

    raw = await router.dispatch(
        "read_source_code",
        {"operation": "read", "repo": "adminbot",
         "path": "services/image_generation.py", "follow": False},
        _ctx())

    payload = json.loads(raw)
    assert payload["status"] == sr.STATUS_OK, payload
    assert payload["provider"] == sr.PROVIDER_LOCAL
    assert payload["network_calls"] == 0
    assert stub.calls == []


def test_read_source_code_is_still_announced_as_active_tool():
    names = {row["function"]["name"]
             for row in tool_schemas.active_tools(False, False)}
    assert "read_source_code" in names
