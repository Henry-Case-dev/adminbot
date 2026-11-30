"""SELF-DIAG-01 / D4-B: credential-safe диагностический путь чтения исходников.

Контракт (`plans/features/self-diag-01/requirements-map.json`):

* **SD1-D2-29** — секретные значения исключены из tool call arguments,
  retries, structured exception messages, source references и трасс;
* **SD1-D2-25** — файлы credentials/конфигураций с конфиденциальными
  значениями не отдаются инструменту чтения ни при каком scope;
* **SD1-D4-07/12** — чтение собственного кода идёт от проверенной локальной
  копии/commit-pinned GitHub и не выдаёт неподтверждённое за проверенное;
* **SD1-D4-13** — `read_source_code` не возвращает приватные config/secrets
  paths, backups и `.git`-объекты.

Тесты идут через реальный вход `SourceReader.run` (не через приватные
хелперы): синтетическое локальное дерево на `tmp_path` + deterministic stub
удалённого провайдера, без сети и без реальных секретов. Единственный
«секрет» — маркер, подставленный в существующий sanitizer проекта
(`services.log_ring._SECRETS`), чтобы проверить именно интеграцию, а не
повторную реализацию правил маскировки.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from config.settings import settings
from services import hot_config as hot
from services import log_ring
from services import source_reader as sr

REPO = sr.DEFAULT_REPO_ORIGIN
SHA = "a" * 40
#: Маркер «секретного значения»: подставляется в существующий sanitizer.
LEAK = "ghp_D4B_EGRESS_LEAK_0001"

BASE_FILES = {
    "services/source_reader.py": "def probe():\n    return 42\n",
    "config/settings.py": "APP_VERSION = '2.58.200'\n",
}


# ── герметичное окружение ──────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    monkeypatch.setattr(type(settings), "SOURCE_READ_ENABLED", True)
    monkeypatch.setattr(type(settings), "SOURCE_READ_GITHUB_TOKEN", "")
    monkeypatch.setattr(type(settings), "SELF_DIAG_LOCAL_REPO_ROOT", "")
    monkeypatch.setattr(hot, "get", lambda key, default=None: default)
    monkeypatch.setattr(sr, "_REPO_ORIGIN_LAST", None)
    monkeypatch.setattr(sr, "runtime_application_root", lambda: None)
    monkeypatch.delenv("ADMINBOT_DEPLOYED_SHA", raising=False)
    for name in ("SOURCE_READ_MAX_FILES", "SOURCE_READ_MAX_DEPTH",
                 "SOURCE_READ_MAX_REQUESTS", "SOURCE_READ_CONTENT_SCAN_BYTES"):
        monkeypatch.delenv(name, raising=False)

    async def _budgets_off(chat_id=None):
        return False

    monkeypatch.setattr(sr, "budget_limits_enforced", _budgets_off)
    # Существующий sanitizer проекта знает ровно один «секрет» — маркер.
    monkeypatch.setattr(log_ring, "_SECRETS", (LEAK,))


# ── синтетическое дерево приложения ────────────────────────────────────────

def _tree(tmp_path: Path, files: dict[str, str], *, sha: str = SHA,
          origin: str = REPO) -> Path:
    root = tmp_path / "app"
    root.mkdir(parents=True, exist_ok=True)
    for rel, text in {**BASE_FILES, **files}.items():
        target = root.joinpath(*rel.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="")
    git_dir = root / ".git"
    (git_dir / "refs" / "heads").mkdir(parents=True, exist_ok=True)
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git_dir / "refs" / "heads" / "main").write_text(sha + "\n",
                                                     encoding="utf-8")
    (git_dir / "config").write_text(
        f'[remote "origin"]\n\turl = https://github.com/{origin}.git\n',
        encoding="utf-8")
    return root


def _identity(*, sha: str = SHA, origin: str = REPO) -> dict:
    return {
        "schema": 1, "code": "verified_deployed", "reason": "",
        "repo_origin": origin, "deployed_sha": sha, "checkout_sha": sha,
        "dirty": False, "local_source_verification": "verified_deployed",
        "version_provenance": {"runtime": "2.58.200",
                               "manifest": "2.58.200", "consistent": True},
        "local_identity": {"checkout_sha": sha, "dirty": False,
                           "checkout_mtime": None, "branch": "main"},
    }


class _StubRemote:
    """Deterministic удалённый провайдер: фиксированные байты, без сети."""

    name = sr.PROVIDER_GITHUB
    uses_auth = False
    network_calls = 0

    def __init__(self, files: dict[str, str] | None = None) -> None:
        self.files = dict(files or {})
        self.calls: list[str] = []
        self.refs: list[str] = []
        self.paths: list[str] = []

    async def search_repos(self, query, *, limit=5):
        self.calls.append("search")
        return []

    async def resolve_repo(self, owner, repo):
        self.calls.append("resolve_repo")
        return sr.RepoInfo(owner=owner, name=repo, default_branch="main",
                           language="Python")

    async def resolve_commit(self, repo, ref):
        self.calls.append("resolve_commit")
        self.refs.append(str(ref or ""))
        text = str(ref or "").strip()
        return text.lower() if len(text) == 40 else SHA

    async def list_tree(self, repo, commit):
        self.calls.append("list_tree")
        return sr.TreeListing(entries=[
            sr.TreeEntry(path=path, kind="blob", size=len(text.encode()))
            for path, text in sorted(self.files.items())])

    async def read_file(self, repo, commit, path, *, blob_sha="", **kwargs):
        self.calls.append("read_file")
        self.paths.append(str(path or ""))
        text = self.files.get(path)
        if text is None:
            return None
        return sr.SourceFile(path=path, data=text.encode("utf-8"),
                             sha="", size=len(text.encode()),
                             endpoint=sr.ENDPOINT_CONTENTS)


def _local_reader(tmp_path: Path, files: dict[str, str]) -> sr.SourceReader:
    """Проверенный локальный источник (как в продуктовом local-first пути)."""
    root = _tree(tmp_path, files)
    identity = _identity()
    record = sr.resolve_local_source(
        runtime_root=root, configured_root="", repo_origin=REPO,
        identity_reader=lambda _root: identity)
    provider = sr.LocalSnapshotProvider(
        root, repo_origin=REPO,
        identity_reader=lambda _root: identity, source=record)
    return sr.SourceReader(provider=_StubRemote(), local_provider=provider,
                           repo_origin=REPO)


def _remote_reader(remote: _StubRemote) -> sr.SourceReader:
    """Только удалённый провайдер + известный deployed SHA (без локального)."""
    return sr.SourceReader(
        provider=remote,
        local_source={"usable": False, "verification": "unavailable",
                      "revision": "", "revision_kind": sr.LOCAL_REVISION_NONE,
                      "deployed_sha": SHA, "version_verified": False},
        repo_origin=REPO)


def _without_source_content(payload: dict) -> str:
    """JSON метаданных payload'а без доставленного текста исходника."""
    return json.dumps({key: value for key, value in payload.items()
                       if key not in ("snippet",)},
                      ensure_ascii=False, default=str)


# ── SD1-D2-29: аргументы инструмента и payload ─────────────────────────────

@pytest.mark.asyncio
async def test_query_with_secret_is_masked_in_payload_and_probes(tmp_path):
    reader = _local_reader(tmp_path, {
        "services/plain_module.py": "VALUE = 0\n",
    })
    payload = await reader.run(
        operation=sr.OPERATION_LOCATE, repo=REPO,
        query=f"absent.marker.xyz {LEAK}", follow=False)

    assert payload["status"] == sr.STATUS_NOT_FOUND, payload
    assert LEAK not in _without_source_content(payload)
    assert "***" in payload["query"]
    # Пробы поиска строятся из запроса: значение секрета туда не попадает.
    assert LEAK not in json.dumps(payload["content_search"]["probes"])


@pytest.mark.asyncio
async def test_secret_in_path_argument_is_masked_before_provider_call(tmp_path):
    remote = _StubRemote()
    reader = _remote_reader(remote)
    payload = await reader.run(
        operation=sr.OPERATION_READ, repo=REPO,
        path=f"services/{LEAK}.py", follow=False)

    assert payload["status"] in (sr.STATUS_ERROR, sr.STATUS_NOT_FOUND), payload
    assert LEAK not in _without_source_content(payload)
    # Провайдер не получил исходное значение ни в одном аргументе.
    assert remote.paths == ["services/***.py"]
    assert LEAK not in json.dumps(remote.refs)


@pytest.mark.asyncio
async def test_secret_in_ref_argument_is_masked_before_provider_call(tmp_path):
    remote = _StubRemote({"services/plain_module.py": "VALUE = 0\n"})
    reader = _remote_reader(remote)
    payload = await reader.run(
        operation=sr.OPERATION_READ, repo=REPO,
        ref=f"release-{LEAK}", path="services/plain_module.py", follow=False)

    assert LEAK not in _without_source_content(payload)
    assert all(LEAK not in item for item in remote.refs)


# ── SD1-D2-29: source references, счётчики и подтверждение ─────────────────

@pytest.mark.asyncio
async def test_match_path_with_secret_is_masked_without_count_drift(tmp_path):
    reader = _local_reader(tmp_path, {
        f"services/{LEAK}.py": "TARGET = 'ledger.reconcile.marker'\n",
        "services/caller_module.py": (
            "from services.worker import reconcile\n\n"
            "def run():\n    return reconcile()\n"),
        "services/worker_module.py": (
            "MARKER = 'ledger.reconcile.marker'\n\n"
            "def reconcile():\n    return MARKER\n"),
    })
    payload = await reader.run(
        operation=sr.OPERATION_LOCATE, repo=REPO,
        query="ledger.reconcile.marker", follow=False)

    assert payload["status"] == sr.STATUS_OK, payload
    assert LEAK not in _without_source_content(payload)
    masked = [item for item in payload["matches"]
              if item["path"] == "services/***.py"]
    assert masked, payload["matches"]
    for item in masked:
        assert item["verified"] is False
        assert item["verified_url"] == ""
        assert item["source_id"] == ""
    # Маскировка не меняет число найденных совпадений и их порядок.
    assert payload["match_count"] == len(payload["matches"])


@pytest.mark.asyncio
async def test_continuation_cursor_is_withheld_when_resume_path_is_secret(
        tmp_path, monkeypatch):
    # Одна порция доставленных совпадений заканчивается ВНУТРИ файла, чей путь
    # содержит секретное значение: продолжение не кодируется в opaque cursor.
    files = {
        f"services/{LEAK}.py": (
            "MARKER = 'ledger.reconcile.marker'\n"
            "OTHER = 'ledger.reconcile.marker'\n"),
    }
    monkeypatch.setattr(sr, "_CONTENT_MATCH_DELIVERY_CHARS", 10)
    reader = _local_reader(tmp_path, files)
    payload = await reader.run(
        operation=sr.OPERATION_LOCATE, repo=REPO,
        query="ledger.reconcile.marker", follow=False)

    assert payload["status"] == sr.STATUS_OK, payload
    assert payload["outcome"] == sr.OUTCOME_PARTIAL
    continuation = payload["continuation"]
    assert continuation["remaining"] is True
    assert continuation["cursor"] == ""
    assert continuation["reason"] == "source_reference_redacted"
    assert LEAK not in json.dumps(payload, ensure_ascii=False, default=str)


# ── SD1-D2-29: structured exception messages ───────────────────────────────

def test_exception_detail_masked_but_internal_outcome_tag_is_intact(
        monkeypatch):
    # Секрет — подстрока закрытого тега: маскировка не должна ломать логику
    # выбора исхода, но обязана закрыть значение на выходе.
    monkeypatch.setattr(log_ring, "_SECRETS", ("commit",))
    error = sr.SourceFetchError(sr.ERR_REVISION_MISMATCH, sr.STAGE_FETCH,
                                detail="commit_not_available")

    assert error.detail == "commit_not_available"
    assert "commit_not_available" not in str(error)
    assert error.to_payload()["detail"] == "***_not_available"
    assert sr._outcome_for_error(error, sr._RunState(operation="read")) == (
        sr.OUTCOME_REVISION_MISMATCH)


# ── SD1-D2-25 / SD1-D4-13: credentials не отдаются инструменту ─────────────

@pytest.mark.asyncio
async def test_content_search_never_returns_denied_credential_files(tmp_path):
    reader = _local_reader(tmp_path, {
        ".env": f"TOKEN={LEAK}\nMARKER = 'ledger.reconcile.marker'\n",
        "config/credentials/notes.txt": "ledger.reconcile.marker\n",
        "backups/db.sqlite": "ledger.reconcile.marker\n",
        "services/worker_module.py": "VALUE = 1\n",
    })
    payload = await reader.run(
        operation=sr.OPERATION_LOCATE, repo=REPO,
        query="ledger.reconcile.marker", follow=False)

    assert payload["status"] == sr.STATUS_NOT_FOUND, payload
    assert payload["matches"] == []
    assert LEAK not in json.dumps(payload, ensure_ascii=False, default=str)
    for denied in (".env", "config/credentials/notes.txt", "backups/db.sqlite"):
        assert denied not in json.dumps(payload["content_search"])
        assert denied not in json.dumps(payload.get("not_checked"))


# ── SD1-D4-07: чтение собственного кода остаётся проверенным ───────────────

@pytest.mark.asyncio
async def test_verified_local_read_keeps_pinned_identity_after_sanitizing(
        tmp_path):
    reader = _local_reader(tmp_path, {
        "services/worker_module.py": "def probe():\n    return 42\n",
    })
    payload = await reader.run(
        operation=sr.OPERATION_READ, repo=REPO,
        path="services/worker_module.py", follow=False)

    assert payload["status"] == sr.STATUS_OK, payload
    assert payload["verified"] is True
    assert payload["commit"] == SHA
    selection = payload["source_selection"]
    assert selection["provider"] == sr.PROVIDER_LOCAL
    assert selection["verification"] == sr.LOCAL_VERIFICATION_VERIFIED_RUNNING
    assert selection["version_verified"] is True
    assert selection["deployed_sha"] == SHA
    assert selection["identity"]["commit"] == SHA
    # Санитизация не подменяет identity и не добавляет путь хоста.
    assert str(tmp_path) not in json.dumps(payload, ensure_ascii=False)
