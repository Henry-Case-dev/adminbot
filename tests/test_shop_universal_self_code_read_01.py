"""SHOP-UNIVERSAL-SELF-CODE-READ-01 — natural own-code research contract.

Covers the material F1 finding from SHOP-UNIVERSAL-ACCEPT-01:
* natural-language ``read_source_code`` locate/read must actually search the
  own local snapshot (no ``no_search_probes`` for a natural question);
* model-controlled ``target`` distinguishes own vs external repositories and
  does not silently substitute an unrelated external repository;
* model-controlled ``search_terms`` + natural-language query drive generic
  lexical ranking (no phrase tables or Russian keyword dictionaries);
* verified local bytes/provenance/line ranges are returned; denylist/safety
  behavior is preserved when the query includes search terms.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from config.settings import settings
from services import hot_config as hot
from services import source_reader as sr
from services import source_reuse
from services import tool_schemas
from services.tool_router import ToolContext, ToolDeps, ToolRouter

REPO = sr.DEFAULT_REPO_ORIGIN
SHA = "a" * 40


FILES = {
    "services/memory_store.py": (
        'class MemoryStore:\n'
        '    """Хранилище памяти чата: долгие заметки и контекст."""\n'
        '    def remember(self, item):\n'
        '        self.items.append(item)\n'
    ),
    "services/job_queue.py": (
        'class JobQueue:\n'
        '    """Очередь заданий: планировщик запускает отложенные задачи."""\n'
        '    def schedule(self, job):\n'
        '        self.jobs.append(job)\n'
    ),
    "services/media_gateway.py": (
        'class MediaGateway:\n'
        '    """Отправка медиафайлов и вложений в чат."""\n'
        '    def send_attachment(self, item):\n'
        '        return item\n'
    ),
    "services/unrelated.py": "VALUE = 1\n",
    "tests/test_memory_store.py": "def test_memory():\n    pass\n",
    "docs/overview.md": "Memory storage overview\n",
    ".env": "LLM_API_KEY=SECRET-SHOULD-NOT-LEAK\n",
}


def _tree(tmp_path: Path, files: dict[str, str] | None = None) -> Path:
    root = tmp_path / "app"
    root.mkdir(parents=True, exist_ok=True)
    content = dict(FILES)
    if files is not None:
        content.update(files)
    for rel, text in content.items():
        target = root.joinpath(*rel.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="")
    git_dir = root / ".git"
    (git_dir / "refs" / "heads").mkdir(parents=True, exist_ok=True)
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git_dir / "refs" / "heads" / "main").write_text(
        SHA + "\n", encoding="utf-8")
    (git_dir / "config").write_text(
        f'[remote "origin"]\n\turl = https://github.com/{REPO}.git\n',
        encoding="utf-8")
    return root


def _identity() -> dict:
    return {
        "schema": 1, "code": "verified_deployed", "reason": "",
        "repo_origin": REPO, "deployed_sha": SHA, "checkout_sha": SHA,
        "dirty": False,
        "local_source_verification": "verified_deployed",
        "version_provenance": {"runtime": "2.58.350",
                               "manifest": "2.58.350", "consistent": True},
        "local_identity": {"checkout_sha": SHA, "dirty": False,
                           "checkout_mtime": None, "branch": "main"},
    }


def _resolve(tree: Path) -> dict:
    return sr.resolve_local_source(
        runtime_root=tree, configured_root="", repo_origin=REPO,
        identity_reader=lambda _root: _identity())


class _StubRemote:
    name = sr.PROVIDER_GITHUB
    uses_auth = False
    network_calls = 0

    def __init__(self, *, found: bool = True,
                 files: dict[str, str] | None = None) -> None:
        self.found = found
        self.files = dict(files or {})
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
        return str(ref or "").lower() if len(str(ref or "")) == 40 else SHA

    async def list_tree(self, repo, commit):
        self.calls.append("list_tree")
        return sr.TreeListing(entries=[
            sr.TreeEntry(path=path, kind="blob", size=len(text.encode()))
            for path, text in sorted(self.files.items())])

    async def read_file(self, repo, commit, path, *, blob_sha="", **kwargs):
        self.calls.append("read_file")
        text = self.files.get(path)
        if text is None:
            return None
        return sr.SourceFile(path=path, data=text.encode("utf-8"),
                             sha="", size=len(text.encode()),
                             endpoint=sr.ENDPOINT_CONTENTS)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    source_reuse.clear()
    monkeypatch.setattr(type(settings), "SOURCE_READ_ENABLED", True)
    monkeypatch.setattr(type(settings), "SOURCE_READ_GITHUB_TOKEN", "")
    monkeypatch.setattr(type(settings), "SELF_DIAG_LOCAL_REPO_ROOT", "")
    monkeypatch.setattr(hot, "get", lambda key, default=None: default)
    monkeypatch.setattr(sr, "_REPO_ORIGIN_LAST", None)
    monkeypatch.setattr(sr, "runtime_application_root", lambda: None)
    monkeypatch.delenv("ADMINBOT_DEPLOYED_SHA", raising=False)

    async def _budgets_off(chat_id=None):
        return False

    monkeypatch.setattr(sr, "budget_limits_enforced", _budgets_off)


def _reader(tmp_path: Path, *, remote: _StubRemote | None = None,
            files: dict[str, str] | None = None,
            replace_files: bool = False) -> sr.SourceReader:
    tree = _tree(tmp_path, files if not replace_files else {})
    if replace_files:
        for rel, text in (files or {}).items():
            target = tree.joinpath(*rel.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="")
            if rel in FILES:
                continue
        # Remove default fixture files when caller wants an isolated set.
        for rel in FILES:
            if rel in (files or {}):
                continue
            target = tree.joinpath(*rel.split("/"))
            if target.is_file():
                target.unlink()
    record = _resolve(tree)
    provider = sr.LocalSnapshotProvider(
        tree, repo_origin=REPO, identity_reader=lambda _root: _identity(),
        source=record)
    return sr.SourceReader(provider=remote or _StubRemote(),
                           local_provider=provider, repo_origin=REPO)


def _router(reader: sr.SourceReader) -> ToolRouter:
    return ToolRouter(ToolDeps(search=None, memory=None, aliases=None,
                               source_reader=reader))


def _ctx(query: str = "", *, diag: dict | None = None) -> ToolContext:
    ctx = ToolContext(-1000000000000, query, user_id=1)
    if diag is not None:
        ctx.diagnostic_research = dict(diag)
    return ctx


async def _call(router: ToolRouter, ctx: ToolContext, args: dict) -> dict:
    return json.loads(await router._read_source_code(args, ctx))


def _self_identity() -> dict:
    return {
        "target": "self", "repo": REPO, "ref": SHA,
        "ref_source": "deployed_sha", "deployed_sha": SHA,
        "checkout_sha": SHA, "deployed_matches_checkout": True,
        "local_source_verification": "verified_deployed", "dirty": False,
        "conflict": [], "manifest_stale": False,
        "manifest_stale_reason": "", "identity_error": "", "note": "",
        "source": "local", "verification": "verified_deployed",
        "version_verified": True, "files_only": False,
        "selection_reason": "", "source_note": "",
    }


class TestNaturalOwnCodeRetrieval:
    @pytest.mark.asyncio
    async def test_natural_russian_query_without_literals_returns_own_match(
            self, tmp_path):
        """No identifiers/quotes in query — lexical locator still finds it."""
        remote = _StubRemote()
        router = _router(_reader(tmp_path, remote=remote))
        payload = await _call(router, _ctx(), {
            "operation": "read", "target": "self",
            "query": "Бот, посмотри в своём коде, как устроена работа с "
                     "памятью, и коротко расскажи",
            "follow": False,
        })
        assert payload["status"] == sr.STATUS_OK, payload
        assert payload["provider"] == sr.PROVIDER_LOCAL
        assert payload["path"] == "services/memory_store.py"
        assert payload["verified"] is True
        assert payload["network_calls"] == 0
        assert remote.calls == []
        assert payload["content_search"]["probes"] == []
        assert payload["content_search"]["terms"] == ["памятью"]
        assert "MemoryStore" in payload["snippet"]
        assert payload["line_range"] == [1, 4] or (
            payload["line_range"][0] <= 1 <= payload["line_range"][1])
        assert SHA in payload["verified_url"]
        assert payload["verified_url"].startswith("repo://adminbot@")
        assert payload["repo_resolution"]["is_self"] is True
        assert payload["source_target"] == {
            "requested": "self", "resolved": "self", "is_self": True}
        assert str(tmp_path) not in json.dumps(payload, ensure_ascii=False)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("query,terms,expected", [
        ("How does the job queue schedule work in your implementation?",
         ["job", "queue", "schedule"], "services/job_queue.py"),
        ("Как устроена отправка медиафайлов и вложений?",
         ["media", "attachment"], "services/media_gateway.py"),
        ("Где хранится память чата и как её записать?",
         [], "services/memory_store.py"),
    ])
    async def test_independent_mechanism_queries_rank_generically(
            self, tmp_path, query, terms, expected):
        router = _router(_reader(tmp_path))
        args = {"operation": "locate", "target": "self", "query": query,
                "follow": False}
        if terms:
            args["search_terms"] = terms
        payload = await _call(router, _ctx(), args)
        assert payload["status"] == sr.STATUS_OK, payload
        assert payload["path"] == expected
        assert payload["verified"] is True
        assert payload["provider"] == sr.PROVIDER_LOCAL
        assert payload["content_search"]["complete"] is True

    @pytest.mark.asyncio
    async def test_search_terms_bridge_question_and_code_language(
            self, tmp_path):
        # Russian question against a fixture whose matching word is English
        # only: model-provided search_terms are used by the locator.
        files = {
            "services/storage.py": (
                "class MemoryRepository:\n"
                "    def remember_fact(self, value):\n"
                "        return value\n"),
        }
        router = _router(_reader(tmp_path, files=files, replace_files=True))
        payload = await _call(router, _ctx(), {
            "operation": "locate", "target": "self",
            "query": "как устроено хранение сведений",
            "search_terms": ["memory", "repository"],
            "follow": False,
        })
        assert payload["status"] == sr.STATUS_OK, payload
        assert payload["path"] == "services/storage.py"
        assert "MemoryRepository" in payload["snippet"]

    @pytest.mark.asyncio
    async def test_single_natural_word_query_is_stemmed_not_literal(
            self, tmp_path):
        payload = await _call(_router(_reader(tmp_path)), _ctx(), {
            "operation": "locate", "target": "self",
            "query": "память", "follow": False,
        })
        assert payload["status"] == sr.STATUS_OK, payload
        assert payload["path"] == "services/memory_store.py"
        assert payload["content_search"]["probes"] == []
        assert payload["content_search"]["terms"] == ["память"]
        assert payload["verified"] is True

    @pytest.mark.asyncio
    async def test_stopword_only_query_is_honest_no_search_probes(
            self, tmp_path):
        payload = await _call(_router(_reader(tmp_path)), _ctx(), {
            "operation": "locate", "target": "self",
            "query": "как это работает?",
            "follow": False,
        })
        assert payload["status"] == sr.STATUS_NOT_FOUND
        assert payload["reason"] == "no_content_match"
        assert payload["content_search"]["reason"] == "no_search_probes"


class TestSelfExternalTargeting:
    @pytest.mark.asyncio
    async def test_explicit_self_resolves_canonical_identity_without_network(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(sr, "resolve_self_repo_identity",
                            lambda: _self_identity())
        remote = _StubRemote()
        router = _router(_reader(tmp_path, remote=remote))
        # No L1 diagnostic_research; model chose target='self' itself.
        payload = await _call(router, _ctx(diag=None), {
            "operation": "locate", "target": "self",
            "query": "How does memory storage work?",
            "search_terms": ["memory"], "follow": False,
        })
        assert payload["status"] == sr.STATUS_OK, payload
        assert payload["repo"] == REPO
        assert payload["provider"] == sr.PROVIDER_LOCAL
        assert payload["network_calls"] == 0
        assert remote.calls == []
        assert payload["source_target"]["is_self"] is True
        assert payload["source_target"]["resolved"] == "self"
        assert payload["repo_resolution"]["match"] == "self_canonical"
        assert payload["repo_identity"]["target"] == "self"

    @pytest.mark.asyncio
    async def test_explicit_self_ignores_unrelated_external_repo(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(sr, "resolve_self_repo_identity",
                            lambda: _self_identity())
        remote = _StubRemote()
        router = _router(_reader(tmp_path, remote=remote))
        payload = await _call(router, _ctx(diag=None), {
            "operation": "read", "target": "self",
            "repo": "aiogram/aiogram",
            "path": "services/memory_store.py", "follow": False,
        })
        assert payload["status"] == sr.STATUS_OK, payload
        assert payload["repo"] == REPO
        assert payload["provider"] == sr.PROVIDER_LOCAL
        assert payload["source_target"]["is_self"] is True
        assert payload["repo_resolution"]["requested"] == "aiogram/aiogram"
        assert remote.calls == []

    @pytest.mark.asyncio
    async def test_external_target_does_not_substitute_own_repo_or_search_it(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(sr, "resolve_self_repo_identity",
                            lambda: _self_identity())
        remote = _StubRemote(found=False)
        router = _router(_reader(tmp_path, remote=remote))
        payload = await _call(router, _ctx(diag=_self_identity()), {
            "operation": "discover", "target": "external",
            "query": "some external project module", "follow": False,
        })
        assert payload["status"] == sr.STATUS_ERROR
        assert payload["source_target"] == {
            "requested": "external", "resolved": "external", "is_self": False}
        assert payload["repo"] == ""
        assert remote.calls == ["search"]
        assert payload["repo_resolution"].get("is_self") is not True


class TestHonestUnavailableSelf:
    @pytest.mark.asyncio
    async def test_self_source_unavailable_is_honest_not_external_substitute(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(sr, "resolve_self_repo_identity",
                            lambda: _self_identity())
        remote = _StubRemote(found=False)
        record = {"usable": False, "verification": "unavailable",
                  "revision": "", "revision_kind": sr.LOCAL_REVISION_NONE,
                  "deployed_sha": "", "version_verified": False}
        reader = sr.SourceReader(provider=remote, local_source=record,
                                 repo_origin=REPO)
        router = ToolRouter(ToolDeps(search=None, memory=None, aliases=None,
                                     source_reader=reader))
        payload = await _call(router, _ctx(diag=None), {
            "operation": "locate", "target": "self",
            "query": "How does memory work?",
            "search_terms": ["memory"], "follow": False,
        })
        assert payload["status"] == sr.STATUS_ERROR
        assert payload["outcome"] == sr.OUTCOME_SOURCE_UNAVAILABLE
        assert payload["error_detail"]["detail"] == "self_source_unavailable"
        assert payload["source_target"]["is_self"] is True
        assert payload["repo_resolution"]["is_self"] is True
        assert "search" not in remote.calls
        assert payload.get("verified") is False


class TestSchemaAndSafety:
    def test_tool_schema_declares_target_and_search_terms(self):
        fn = tool_schemas.TOOL_READ_SOURCE_CODE["function"]
        props = fn["parameters"]["properties"]
        assert props["target"]["enum"] == ["self", "external"]
        assert props["search_terms"]["type"] == "array"
        assert props["search_terms"]["items"]["type"] == "string"
        desc = fn["description"].casefold()
        assert "own" in desc and "self" in desc
        assert "external" in desc
        assert "search_terms" in desc
        assert "natural" in desc

    @pytest.mark.asyncio
    async def test_invalid_target_and_search_terms_are_typed_errors(
            self, tmp_path):
        router = _router(_reader(tmp_path))
        for args in (
            {"operation": "read", "target": "elsewhere"},
            {"operation": "read", "target": "self",
             "search_terms": {"bad": "shape"}},
        ):
            payload = await _call(router, _ctx(), args)
            assert payload["status"] == "error"
            assert payload["error"] == "invalid_arguments"
            assert payload["retryable"] is False

    @pytest.mark.asyncio
    async def test_denylisted_path_stays_denied_with_target_self_and_terms(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(sr, "resolve_self_repo_identity",
                            lambda: _self_identity())
        payload = await _call(_router(_reader(tmp_path)), _ctx(), {
            "operation": "read", "target": "self", "path": ".env",
            "query": "читай секреты", "search_terms": ["LLM_API_KEY"],
            "follow": False,
        })
        assert payload["status"] == sr.STATUS_ERROR
        assert payload["error"] == sr.ERR_PATH_DENIED
        assert payload["outcome"] == sr.OUTCOME_PERMISSION_DENIED
        assert "SECRET-SHOULD-NOT-LEAK" not in json.dumps(
            payload, ensure_ascii=False)


class TestAdaptiveOwnSourceWiring:
    @staticmethod
    def _schemas():
        names = ("read_source_code",)
        return [s for s in tool_schemas.active_tools(False, False)
                if ((s.get("function") or {}).get("name")) in names]

    @staticmethod
    def _plan(*, with_terms=True):
        from services import direct_l1 as l1
        diag = {"needed": True, "target": "self",
                "sources": ["source_code"]}
        if with_terms:
            diag.update({
                "query": "memory implementation",
                "search_terms": ["memory", "store"],
            })
        return l1.normalize_l1_plan({
            "action": "reply", "confidence": 0.9,
            "response_act": "explanation",
            "capabilities_needed": ["source_code"],
            "execution_mode": "adaptive_tool_chain",
            "diagnostic_research": diag,
        })

    def test_normalize_diagnostic_research_parses_model_search_guidance(self):
        from services import direct_l1 as l1
        plan = self._plan()
        diag = plan.diagnostic_research
        assert diag.query == "memory implementation"
        assert diag.search_terms == ("memory", "store")
        normalized = l1.normalize_diagnostic_research({
            "needed": True, "target": "self", "sources": ["source_code"],
            "query": "  find module ",
            "search_terms": ["memory", "Memory", 123, "", "store"],
        })
        assert normalized.query == "find module"
        assert normalized.search_terms == ("memory", "store")
        external = l1.normalize_diagnostic_research({
            "needed": True, "target": "external",
            "sources": ["source_code"], "repo": "acme/mod",
            "path": "src/a.py", "ref": "main",
        })
        assert external.repo == "acme/mod"
        assert external.path == "src/a.py"
        assert external.ref == "main"

    @pytest.mark.asyncio
    async def test_deterministic_source_step_uses_model_terms_once(self):
        from services import direct_execution as dx
        dispatched = []

        class _Router:
            async def dispatch(self, name, arguments, ctx):
                dispatched.append({"tool": name, "arguments": dict(arguments)})
                return json.dumps({
                    "status": "ok", "verified": True,
                    "repo": REPO, "provider": "local_snapshot",
                    "path": "services/memory_store.py",
                    "snippet": "class MemoryStore:\n    pass\n",
                    "line_range": [1, 2], "source_id": "x",
                    "provenance": {"sha256": "x"}, "truncation": {},
                    "network_calls": 0,
                    "source_target": {"requested": "self",
                                      "resolved": "self", "is_self": True},
                })

        class _Orch:
            def __init__(self):
                self.calls = 0

            async def generate(self, messages, **kwargs):
                self.calls += 1
                return json.dumps({"action": "finish", "reason": "done"})

        orch = _Orch()
        result = await dx.run_tool_phase(
            plan=self._plan(), router=_Router(), ctx=_ctx(),
            query="Бот, посмотри в своём коде, как устроена работа с памятью",
            chat_id=-1000000000000, correlation_id="selfcode-1",
            tool_schemas=self._schemas(), llm=orch,
            required_caps=("source_code",),
            announced={"read_source_code"})
        assert result.mode == dx.EXECUTION_ADAPTIVE
        assert len(dispatched) == 1
        args = dispatched[0]["arguments"]
        assert args["target"] == "self"
        assert args["operation"] == "read"
        assert args["query"] == "memory implementation"
        assert args["search_terms"] == ["memory", "store"]
        assert orch.calls == 0

    @pytest.mark.asyncio
    async def test_deterministic_source_step_without_terms_still_targets_self(
            self):
        from services import direct_execution as dx
        dispatched = []

        class _Router:
            async def dispatch(self, name, arguments, ctx):
                dispatched.append({"tool": name, "arguments": dict(arguments)})
                return json.dumps({
                    "status": "ok", "verified": True, "repo": REPO,
                    "provider": "local_snapshot",
                    "path": "services/memory_store.py", "snippet": "x",
                    "line_range": [1, 1], "source_id": "x",
                    "provenance": {"sha256": "x"}, "truncation": {},
                    "network_calls": 0,
                })

        class _FinishOrch:
            async def generate(self, messages, **kwargs):
                return json.dumps({"action": "finish", "reason": "enough"})

        result = await dx.run_tool_phase(
            plan=self._plan(with_terms=False), router=_Router(), ctx=_ctx(),
            query="Бот, посмотри в своём коде, как устроена работа с памятью",
            chat_id=-1000000000000, correlation_id="selfcode-2",
            tool_schemas=self._schemas(), llm=_FinishOrch(),
            required_caps=("source_code",),
            announced={"read_source_code"})
        assert result.mode == dx.EXECUTION_ADAPTIVE
        assert [d["tool"] for d in dispatched] == ["read_source_code"]
        args = dispatched[0]["arguments"]
        assert args.get("target") == "self"
        assert "search_terms" not in args


class TestMixedLiteralAndNaturalSearch:
    @pytest.mark.asyncio
    async def test_uppercase_literal_does_not_discard_search_terms_lowercase(
            self, tmp_path):
        files = {
            "services/sqlite_store.py": (
                "import sqlite3\n"
                "DOC = 'database memory helper'\n"),
        }
        router = _router(_reader(tmp_path, files=files, replace_files=True))
        payload = await _call(router, _ctx(), {
            "operation": "locate", "target": "self",
            "query": "Как в твоём коде устроена работа с SQLite?",
            "search_terms": ["sqlite", "database", "memory"],
            "follow": False,
        })
        assert payload["status"] == sr.STATUS_OK, payload
        assert payload["path"] == "services/sqlite_store.py"
        assert payload["verified"] is True
        assert "SQLite" in payload["content_search"]["probes"]
        terms = payload["content_search"]["terms"]
        assert "sqlite" in terms and "database" in terms and "memory" in terms

    @pytest.mark.asyncio
    async def test_literal_match_ranks_above_lexical_fallback(
            self, tmp_path):
        files = {
            "services/a_exact.py": 'NAME = "SQLite"\n',
            "services/z_lower.py": (
                "import sqlite3\n# sqlite database memory helper\n"
                "def connect():\n    return sqlite3.connect(':memory:')\n"),
        }
        router = _router(_reader(tmp_path, files=files, replace_files=True))
        payload = await _call(router, _ctx(), {
            "operation": "locate", "target": "self",
            "query": "Как в твоём коде устроена работа с SQLite?",
            "search_terms": ["sqlite", "database", "memory"],
            "follow": False,
        })
        assert payload["status"] == sr.STATUS_OK, payload
        assert payload["path"] == "services/a_exact.py"
        assert "SQLite" in payload["snippet"]

    @pytest.mark.asyncio
    async def test_underscore_identifier_search_terms_stay_precise(
            self, tmp_path):
        files = {
            "services/a_smartmodule_utils.py": (
                "def smart_message():\n    return 1\n"),
            "services/z_database.py": (
                "async def save_smart_message(self, rec):\n"
                "    return rec\n"),
        }
        router = _router(_reader(tmp_path, files=files, replace_files=True))
        payload = await _call(router, _ctx(), {
            "operation": "locate", "target": "self",
            "query": "Бот, посмотри в своём коде функцию save_smart_message "
                     "и коротко объясни",
            "search_terms": ["save_smart_message"], "follow": False,
        })
        assert payload["status"] == sr.STATUS_OK, payload
        assert payload["path"] == "services/z_database.py"
        terms = payload["content_search"]["terms"]
        assert "save_smart_message" in terms
        assert not ({"save", "smart", "message"} & set(terms))

    @pytest.mark.asyncio
    async def test_camelcase_acronym_hyphen_tokens_keep_lexical_terms(
            self, tmp_path):
        files = {
            "services/sync_store.py": (
                "import sqlite3\n"
                "# memory_store uses github sync for background-jobs and fsm\n"
                "def sync():\n    return memory_store\n"),
        }
        router = _router(_reader(tmp_path, files=files, replace_files=True))
        payload = await _call(router, _ctx(), {
            "operation": "locate", "target": "self",
            "query": ("Как устроена работа с MemoryStore, GitHub и "
                      "background-jobs в FSM?"),
            "search_terms": ["memory_store", "github", "jobs", "fsm"],
            "follow": False,
        })
        assert payload["status"] == sr.STATUS_OK, payload
        assert payload["path"] == "services/sync_store.py"
        terms = payload["content_search"]["terms"]
        assert "memory_store" in terms
        assert "github" in terms
        assert "jobs" in terms or "background" in terms


class TestReuseMetadataAndQueryScope:
    @pytest.mark.asyncio
    async def test_self_reuse_returns_target_and_identity_metadata(
            self, tmp_path):
        router = _router(_reader(tmp_path))
        claim = {"entity": "memory research", "relation": "spec"}
        args = {
            "operation": "locate", "target": "self",
            "query": "как устроена работа с памятью",
            "search_terms": ["memory", "store"],
            "claim": claim, "follow": False,
        }
        first = await _call(router, _ctx(), dict(args))
        assert first["status"] == sr.STATUS_OK, first
        assert first["path"] == "services/memory_store.py"
        assert first["reused"] is False
        assert first["verified"] is True
        second = await _call(router, _ctx(), dict(args))
        assert second["reused"] is True
        assert second["network_calls"] == 0
        assert second["snippet"] == first["snippet"]
        assert second["source_target"] == {
            "requested": "self", "resolved": "self", "is_self": True}
        assert second["repo_resolution"]["is_self"] is True
        assert second["repo_resolution"]["resolved_repo"] == REPO
        assert second["repo_identity"]["target"] == "self"
        assert second["repo_identity"]["repo"] == REPO
        assert second["search_terms"] == ["memory", "store"]
        assert str(tmp_path) not in json.dumps(second, ensure_ascii=False)

    @pytest.mark.asyncio
    async def test_different_query_does_not_reuse_previous_file(
            self, tmp_path):
        router = _router(_reader(tmp_path))
        claim = {"entity": "own mechanisms", "relation": "spec"}
        first = await _call(router, _ctx(), {
            "operation": "locate", "target": "self",
            "query": "как устроена работа с памятью",
            "search_terms": ["memory"], "claim": claim, "follow": False,
        })
        assert first["path"] == "services/memory_store.py"
        second = await _call(router, _ctx(), {
            "operation": "locate", "target": "self",
            "query": "как работает очередь заданий",
            "search_terms": ["job", "queue"], "claim": claim, "follow": False,
        })
        assert second.get("reused") is not True
        assert second["path"] == "services/job_queue.py"
        assert second["status"] == sr.STATUS_OK

    @pytest.mark.asyncio
    async def test_different_search_terms_do_not_reuse_previous_file(
            self, tmp_path):
        router = _router(_reader(tmp_path))
        claim = {"entity": "same query different terms",
                 "relation": "spec"}
        base = {
            "operation": "locate", "target": "self",
            "query": "как устроена работа", "claim": claim,
            "follow": False,
        }
        first = await _call(router, _ctx(),
                            dict(base, search_terms=["memory"]))
        assert first["path"] == "services/memory_store.py"
        second = await _call(router, _ctx(),
                             dict(base, search_terms=["job", "queue"]))
        assert second.get("reused") is not True
        assert second["path"] == "services/job_queue.py"

    @pytest.mark.asyncio
    async def test_external_reuse_metadata_and_term_scoping(self, tmp_path):
        remote = _StubRemote(files={
            "src/alpha.py": "def alpha():\n    return 1\n",
            "src/beta.py": "def beta():\n    return 2\n",
        })
        record = {"usable": False, "verification": "unavailable",
                  "revision": "", "revision_kind": sr.LOCAL_REVISION_NONE,
                  "deployed_sha": "", "version_verified": False}
        reader = sr.SourceReader(provider=remote, local_source=record,
                                 repo_origin=REPO)
        router = ToolRouter(ToolDeps(search=None, memory=None, aliases=None,
                                     source_reader=reader))
        claim = {"entity": "external alpha", "relation": "spec"}
        base = {
            "operation": "locate", "target": "external",
            "repo": "other/ext", "ref": "main", "claim": claim,
            "follow": False,
        }
        args = dict(base, query="find alpha", search_terms=["alpha"])
        first = await _call(router, _ctx(), dict(args))
        assert first["status"] == sr.STATUS_OK, first
        assert first["path"] == "src/alpha.py"
        second = await _call(router, _ctx(), dict(args))
        assert second["reused"] is True
        assert second["source_target"] == {
            "requested": "external", "resolved": "external", "is_self": False}
        assert second["repo_resolution"] == {}
        assert "repo_identity" not in second
        assert second["search_terms"] == ["alpha"]
        third = await _call(router, _ctx(), dict(
            base, query="find beta", search_terms=["beta"]))
        assert third.get("reused") is not True
        assert third["path"] == "src/beta.py"
