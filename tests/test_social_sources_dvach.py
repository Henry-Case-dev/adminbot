"""LP-12-A (EPIC-LIVING-PERSONALITY §12.2–§12.4) — dvach adapter tests.

Контракт проверяется независимо от реализации:
  * сообщения/даты/родители/границы сохраняются;
  * HTML, включая ``<script>``/``<style>``, никогда не попадает в markdown;
  * отсутствующие значения остаются ``None``, а не ``0``;
  * контролируемые отказы (404 ``code -3``, 429, timeout,
    ``destination_blocked``) дают типизированный ``SocialResult``;
  * поиск/архив 2ch честно ``unsupported`` и не ходит в сеть.

Сеть не нужна: фейковый fetcher фиксирует ровно те вызовы, которые
разрешены контрактом (все HTTP — через SafeFetcher-совместимый контракт).
"""
import json
from pathlib import Path

import pytest

from services import safe_fetch
from services.social_sources.contract import (
    COMPLETENESS_COMPLETE,
    COMPLETENESS_PARTIAL,
    STATUS_ERROR,
    STATUS_OK,
    STATUS_PARTIAL,
    STATUS_UNSUPPORTED,
    SocialBatch,
    SocialError,
    SocialHit,
    SocialResult,
)
from services.social_sources.dvach import (
    BOARDS_MAX_BYTES,
    DvachAdapter,
    is_dvach_host,
    is_dvach_url,
    parse_dvach_url,
    render_board_markdown,
    render_thread_markdown,
    strip_html,
)

FIXTURES = Path(__file__).parent / "fixtures" / "social_sources"
BASE = "https://2ch.su"
THREAD_URL = f"{BASE}/api/mobile/v2/after/ai/299474/299474"
INFO_URL = f"{BASE}/api/mobile/v2/info/ai/299474"
BOARDS_URL = f"{BASE}/api/mobile/v2/boards"
CATALOG_URL = f"{BASE}/ai/catalog.json"
INDEX_URL = f"{BASE}/ai/index.json"


def _load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _json_text(name: str) -> str:
    return json.dumps(_load(name), ensure_ascii=False)


class FakeFetcher:
    """SafeFetcher-совместимый двойник: только fetch_json/fetch_text."""

    def __init__(self, *, json_routes=None, text_routes=None, errors=None):
        self.json_routes = dict(json_routes or {})
        self.text_routes = dict(text_routes or {})
        self.errors = dict(errors or {})
        self.calls = []

    def _resolve(self, kind, url):
        if url in self.errors:
            raise self.errors[url]
        routes = self.json_routes if kind == "json" else self.text_routes
        if url not in routes:
            raise AssertionError(f"unexpected {kind} request: {url}")
        return routes[url]

    async def fetch_json(self, url, **kwargs):
        self.calls.append(("json", url, kwargs))
        return self._resolve("json", url)

    async def fetch_text(self, url, **kwargs):
        self.calls.append(("text", url, kwargs))
        payload = self._resolve("text", url)
        return payload if isinstance(payload, str) else json.dumps(
            payload, ensure_ascii=False)


def _thread_fetcher(*, posts="thread_299474.json",
                    info="thread_info.json", extra_json=None,
                    extra_text=None, errors=None) -> FakeFetcher:
    text_routes = {THREAD_URL: _json_text(posts), INFO_URL: _json_text(info)}
    text_routes.update(extra_text or {})
    json_routes = dict(extra_json or {})
    return FakeFetcher(json_routes=json_routes, text_routes=text_routes,
                       errors=errors)


def _adapter(**kwargs) -> DvachAdapter:
    kwargs.setdefault("now_fn", lambda: 1764600000.0)
    return DvachAdapter(**kwargs)


# ── контракт ────────────────────────────────────────────────────────────────

class TestContract:
    def test_missing_values_are_unknown_not_zero(self):
        hit = SocialHit(platform="dvach", operation="read", backend="api")
        data = hit.to_dict()
        assert data["engagement"] is None
        assert data["author"] is None
        assert data["published_at"] is None
        assert data["parent_id"] is None
        assert data["thread_id"] is None
        assert "0" not in json.dumps(data["engagement"])

    def test_statuses_serialize(self):
        unsupported = SocialResult.unsupported(
            platform="dvach", operation="search", message="no native search")
        data = unsupported.to_dict()
        assert data["status"] == STATUS_UNSUPPORTED
        assert data["batch"] is None
        assert data["safe_error"] is None

        error = SocialResult.error(
            platform="dvach", operation="read", backend="api",
            error=SocialError("not_found", "upstream", "gone",
                              upstream_code=-3))
        payload = error.to_dict()
        assert payload["status"] == STATUS_ERROR
        assert payload["safe_error"]["code"] == "not_found"
        assert payload["safe_error"]["upstream_code"] == -3

    def test_batch_count_and_hits(self):
        hit = SocialHit(platform="dvach", operation="read", backend="api",
                        publication_id="1")
        batch = SocialBatch(platform="dvach", operation="read",
                            backend="api", status=STATUS_OK, hits=(hit,),
                            completeness=COMPLETENESS_COMPLETE)
        result = SocialResult.from_batch(batch)
        assert result.hits == (hit,)
        assert batch.to_dict()["count"] == 1


# ── HTML → текст ────────────────────────────────────────────────────────────

class TestStripHtml:
    def test_script_and_style_never_leak(self):
        raw = _load("thread_299474.json")["posts"][0]["comment"]
        text = strip_html(raw)
        assert "aiNavInit" not in text
        assert "do-not-leak" not in text
        assert "<script" not in text.lower()
        assert "<style" not in text.lower()
        assert "Привет & мир" in text
        assert "Вторая строка с жирным." in text
        assert "Вторая строка" in text.splitlines()[1]

    def test_quote_anchors_preserved(self):
        text = strip_html(
            '<a href="/ai/res/299474.html#299475">&gt;&gt;299475</a><br>ok')
        assert ">>299475" in text
        assert "ok" in text

    def test_empty_quote_anchor_uses_fragment(self):
        text = strip_html('<a href="/ai/res/299474.html#299476"></a>')
        assert text == ">>299476"

    def test_collapse_for_board_info(self):
        text = strip_html("<div>a</div><br><style>.x{}</style><div>b</div>",
                          collapse=True)
        assert text == "a b"
        assert "\n" not in text


# ── каталог досок ───────────────────────────────────────────────────────────

class TestBoards:
    @pytest.mark.asyncio
    async def test_boards_parsed_and_info_stripped(self):
        fetcher = FakeFetcher(json_routes={BOARDS_URL: _load(
            "boards_trimmed.json")})
        adapter = _adapter(fetcher=fetcher)
        result = await adapter.list_boards()
        assert result.status == STATUS_OK
        assert len(result.hits) == 3
        ai = result.hits[0]
        assert ai.publication_id == "ai"
        assert ai.title == "Искусственный интеллект"
        assert ai.url == f"{BASE}/ai/"
        assert "Правила простые." in ai.text
        assert "alert" not in ai.text
        assert ai.extra["category"] == "Техника и софт"
        pr = result.hits[1]
        assert "Код, архитектура и инструменты" in pr.text
        assert "color:red" not in pr.text
        assert fetcher.calls[0][2]["max_bytes"] == BOARDS_MAX_BYTES
        assert fetcher.calls[0][2]["trusted"] is False

    @pytest.mark.asyncio
    async def test_boards_cache_and_force_refresh(self):
        fetcher = FakeFetcher(json_routes={BOARDS_URL: _load(
            "boards_trimmed.json")})
        adapter = _adapter(fetcher=fetcher)
        first = await adapter.list_boards()
        second = await adapter.list_boards()
        assert len(fetcher.calls) == 1
        assert second.retrieved_at == first.retrieved_at
        await adapter.list_boards(force_refresh=True)
        assert len(fetcher.calls) == 2

    @pytest.mark.asyncio
    async def test_boards_fetch_error_is_typed(self):
        error = safe_fetch.SafeFetchError("safe_fetch_timeout", "stream",
                                          "request timeout", retryable=True)
        fetcher = FakeFetcher(errors={BOARDS_URL: error})
        result = await _adapter(fetcher=fetcher).list_boards()
        assert result.status == STATUS_ERROR
        assert result.safe_error.code == "safe_fetch_timeout"
        assert result.safe_error.retryable is True

    @pytest.mark.asyncio
    async def test_boards_non_list_payload(self):
        fetcher = FakeFetcher(json_routes={BOARDS_URL: {"error": "bad"}})
        result = await _adapter(fetcher=fetcher).list_boards()
        assert result.status == STATUS_ERROR
        assert result.safe_error.code == "invalid_response"


# ── чтение треда ────────────────────────────────────────────────────────────

class TestThreadReading:
    @pytest.mark.asyncio
    async def test_thread_ids_dates_parents_preserved(self):
        adapter = _adapter(fetcher=_thread_fetcher())
        result = await adapter.read_thread("ai", "299474")
        assert result.status == STATUS_OK, result.to_dict()
        assert len(result.hits) == 4
        op, reply, nested, deleted = result.hits
        assert op.publication_id == "299474"
        assert op.thread_id == "299474"
        assert op.parent_id is None
        assert op.title == "Тестовый тред про нейросети"
        assert op.published_at.startswith("2023-05-14T")
        assert op.engagement == {"views": 249323}
        assert op.extra["attachments_count"] == 1
        assert reply.parent_id == "299474"
        assert reply.author == "Аноним !!tripcode"
        assert reply.published_at.startswith("2023-05-14T")
        assert nested.parent_id == "299475"
        assert nested.engagement == {"likes": 2, "dislikes": 0}
        assert deleted.parent_id == "299474"
        assert deleted.author is None
        assert deleted.published_at is None
        assert deleted.text == "[удалён]"
        assert deleted.completeness == COMPLETENESS_COMPLETE

    @pytest.mark.asyncio
    async def test_thread_text_has_no_script_or_style(self):
        result, markdown = await _adapter(
            fetcher=_thread_fetcher()).read_url(
                "https://2ch.su/ai/res/299474.html")
        assert result.status == STATUS_OK
        joined = "\n".join(hit.text for hit in result.hits) + markdown
        assert "aiNavInit" not in joined
        assert "do-not-leak" not in joined
        assert "<script" not in joined.lower()
        assert "<style" not in joined.lower()
        assert "pic.jpg" not in joined
        assert "/src/" not in joined

    @pytest.mark.asyncio
    async def test_markdown_deterministic_structure_and_boundaries(self):
        adapter = _adapter(fetcher=_thread_fetcher())
        result, markdown = await adapter.read_url(
            "https://2ch.su/ai/res/299474.html#299475")
        _, markdown_again = await adapter.read_url(
            "https://2ch.su/ai/res/299474.html#299475")
        assert markdown == markdown_again
        assert markdown.startswith("# 2ch /ai/ thread 299474")
        assert "Posts known: 4" in markdown
        assert "Focused post: >>299475" in markdown
        assert markdown.count("\n## Post ") == 4
        positions = [markdown.index(f"## Post {num}")
                     for num in (299474, 299475, 299476, 299477)]
        assert positions == sorted(positions)
        assert "In reply to: >>299474" in markdown
        assert "In reply to: >>299475" in markdown
        assert "Subject: Тестовый тред про нейросети" in markdown
        assert "Author: Аноним !!tripcode" in markdown
        assert "[удалён]" in markdown
        assert "[text unavailable]" not in markdown
        assert "Attachments: 1 (metadata only, not downloaded)" in markdown

    @pytest.mark.asyncio
    async def test_thread_uses_safe_fetcher_contract_only(self):
        fetcher = _thread_fetcher()
        await _adapter(fetcher=fetcher).read_thread("ai", "299474")
        assert [call[0] for call in fetcher.calls] == ["text", "text"]
        assert {call[1] for call in fetcher.calls} == {THREAD_URL, INFO_URL}
        assert all(call[2]["trusted"] is False for call in fetcher.calls)

    @pytest.mark.asyncio
    async def test_thread_info_failure_is_partial_honest(self):
        error = safe_fetch.SafeFetchError("safe_fetch_timeout", "stream",
                                          "timeout", retryable=True)
        fetcher = _thread_fetcher(errors={INFO_URL: error})
        result = await _adapter(fetcher=fetcher).read_thread("ai", "299474")
        assert result.status == STATUS_PARTIAL
        assert result.batch.completeness == COMPLETENESS_PARTIAL
        assert "thread_info_unavailable:safe_fetch_timeout" \
            in result.batch.errors

    @pytest.mark.asyncio
    async def test_missing_thread_404_code_minus_three(self):
        payload = {"result": 0,
                   "error": {"code": -3, "message": "Тред не существует."}}
        fetcher = _thread_fetcher(extra_text={THREAD_URL: payload})
        result = await _adapter(fetcher=fetcher).read_thread("ai", "299474")
        assert result.status == STATUS_ERROR
        assert result.safe_error.code == "not_found"
        assert result.safe_error.upstream_code == -3
        assert result.safe_error.retryable is False

    @pytest.mark.asyncio
    async def test_rate_limited_429_is_retryable(self):
        payload = {"result": 0,
                   "error": {"code": 429, "message": "Too many requests"}}
        fetcher = _thread_fetcher(extra_text={THREAD_URL: payload})
        result = await _adapter(fetcher=fetcher).read_thread("ai", "299474")
        assert result.status == STATUS_ERROR
        assert result.safe_error.code == "rate_limited"
        assert result.safe_error.retryable is True

    @pytest.mark.asyncio
    async def test_timeout_is_typed(self):
        error = safe_fetch.SafeFetchError("safe_fetch_timeout", "stream",
                                          "request timeout", retryable=True)
        fetcher = _thread_fetcher(errors={THREAD_URL: error})
        result = await _adapter(fetcher=fetcher).read_thread("ai", "299474")
        assert result.status == STATUS_ERROR
        assert result.safe_error.code == "safe_fetch_timeout"
        assert result.safe_error.retryable is True

    @pytest.mark.asyncio
    async def test_destination_blocked_is_typed(self):
        error = safe_fetch.SafeFetchError("destination_blocked", "connect",
                                          "actual peer not validated")
        fetcher = _thread_fetcher(errors={THREAD_URL: error})
        result = await _adapter(fetcher=fetcher).read_thread("ai", "299474")
        assert result.status == STATUS_ERROR
        assert result.safe_error.code == "destination_blocked"
        assert result.safe_error.stage == "connect"

    @pytest.mark.asyncio
    async def test_non_json_body_is_invalid_response(self):
        fetcher = _thread_fetcher(
            extra_text={THREAD_URL: "<html>rate limited</html>"})
        result = await _adapter(fetcher=fetcher).read_thread("ai", "299474")
        assert result.status == STATUS_ERROR
        assert result.safe_error.code == "invalid_response"

    @pytest.mark.asyncio
    async def test_unparsable_post_skipped_as_partial(self):
        result = await _adapter(
            fetcher=_thread_fetcher(posts="thread_invalid_post.json",
                                    info="thread_info.json")
        ).read_thread("ai", "299474")
        assert result.status == STATUS_PARTIAL
        assert len(result.hits) == 2
        assert "post_skipped:missing_num" in result.batch.errors
        assert result.batch.completeness == COMPLETENESS_PARTIAL

    @pytest.mark.asyncio
    async def test_server_truncation_marked_partial(self):
        info = {"result": 1, "thread": {"num": 299474,
                                        "timestamp": 1684052877,
                                        "posts": 999}}
        fetcher = FakeFetcher(text_routes={
            THREAD_URL: _json_text("thread_299474.json"),
            INFO_URL: json.dumps(info)})
        truncated = await _adapter(fetcher=fetcher).read_thread("ai", "299474")
        assert truncated.status == STATUS_PARTIAL
        assert "thread_truncated_by_server" in truncated.batch.errors

    @pytest.mark.asyncio
    async def test_empty_thread_is_typed_error(self):
        payload = {"result": 1, "posts": []}
        fetcher = _thread_fetcher(extra_text={THREAD_URL: payload})
        result = await _adapter(fetcher=fetcher).read_thread("ai", "299474")
        assert result.status == STATUS_ERROR
        assert result.safe_error.code == "empty_thread"

    @pytest.mark.asyncio
    async def test_invalid_identifiers_no_network(self):
        fetcher = _thread_fetcher()
        adapter = _adapter(fetcher=fetcher)
        assert (await adapter.read_thread("../etc", "1")).safe_error.code \
            == "invalid_argument"
        assert (await adapter.read_thread("ai", "1x")).safe_error.code \
            == "invalid_argument"
        assert fetcher.calls == []


# ── один пост ───────────────────────────────────────────────────────────────

class TestPostReading:
    @pytest.mark.asyncio
    async def test_single_post_parsed(self):
        url = f"{BASE}/api/mobile/v2/post/ai/299475"
        payload = {"result": 1, "post": {
            "num": 299475, "parent": 299474, "board": "ai",
            "timestamp": 1684053000, "date": "14/05/23",
            "comment": "<a href=\"/ai/res/299474.html#299474\">>>299474</a>"
                       "<br>Ответ", "name": "Аноним"}}
        adapter = _adapter(fetcher=FakeFetcher(
            text_routes={url: json.dumps(payload, ensure_ascii=False)}))
        result = await adapter.read_post("ai", "299475", thread="299474")
        assert result.status == STATUS_OK
        hit = result.hits[0]
        assert hit.publication_id == "299475"
        assert hit.thread_id == "299474"
        assert hit.parent_id == "299474"
        assert hit.url.endswith("/ai/res/299474.html#299475")
        assert ">>299474" in hit.text

    @pytest.mark.asyncio
    async def test_missing_post_is_typed(self):
        url = f"{BASE}/api/mobile/v2/post/ai/999999"
        payload = {"result": 0,
                   "error": {"code": -3, "message": "Пост не найден."}}
        adapter = _adapter(fetcher=FakeFetcher(
            text_routes={url: json.dumps(payload, ensure_ascii=False)}))
        result = await adapter.read_post("ai", "999999")
        assert result.status == STATUS_ERROR
        assert result.safe_error.code == "not_found"


# ── обзор доски ─────────────────────────────────────────────────────────────

class TestBoardOverview:
    @pytest.mark.asyncio
    async def test_catalog_overview_parsed(self):
        fetcher = FakeFetcher(text_routes={
            CATALOG_URL: _json_text("catalog_excerpt.json")})
        adapter = _adapter(fetcher=fetcher)
        result = await adapter.read_board("ai", source="catalog")
        assert result.status == STATUS_OK
        assert len(result.hits) == 2
        first = result.hits[0]
        assert first.publication_id == "299474"
        assert first.title == "Тестовый тред про нейросети"
        assert first.text == "Обсуждение локальных моделей"
        assert first.engagement == {"replies": 1496, "views": 249323}
        assert "display:none" not in first.text
        assert first.url == f"{BASE}/ai/res/299474.html"
        markdown = render_board_markdown(result, parse_dvach_url(
            "https://2ch.su/ai/"))
        assert markdown.startswith("# 2ch /ai/ board overview")
        assert "## Thread 299474" in markdown
        assert "Replies: 1496" in markdown
        assert "<style" not in markdown.lower()

    @pytest.mark.asyncio
    async def test_index_overview_uses_op_and_size_profile(self):
        fetcher = FakeFetcher(text_routes={
            INDEX_URL: _json_text("index_excerpt.json")})
        adapter = _adapter(fetcher=fetcher)
        result = await adapter.read_board("ai", source="index")
        assert result.status == STATUS_OK
        first = result.hits[0]
        assert first.publication_id == "299474"
        assert first.title == "Тестовый тред про нейросети"
        assert "alert" not in first.text
        call = fetcher.calls[0]
        assert call[2]["trusted"] is False
        assert call[2]["max_bytes"] == 4 * 1024 * 1024
        assert call[2]["timeout"] == 25.0

    @pytest.mark.asyncio
    async def test_catalog_uses_larger_profile(self):
        fetcher = FakeFetcher(text_routes={
            CATALOG_URL: _json_text("catalog_excerpt.json")})
        await _adapter(fetcher=fetcher).read_board("ai", source="catalog")
        call = fetcher.calls[0]
        assert call[2]["max_bytes"] == 12 * 1024 * 1024
        assert call[2]["timeout"] == 45.0

    @pytest.mark.asyncio
    async def test_overview_without_threads_is_typed(self):
        fetcher = FakeFetcher(text_routes={INDEX_URL: '{"threads": null}'})
        result = await _adapter(fetcher=fetcher).read_board("ai")
        assert result.status == STATUS_ERROR
        assert result.safe_error.code == "invalid_response"


# ── поиск/архив ─────────────────────────────────────────────────────────────

class TestSearchUnsupported:
    @pytest.mark.asyncio
    async def test_search_is_unsupported_without_network(self):
        fetcher = FakeFetcher()
        adapter = _adapter(fetcher=fetcher)
        result = await adapter.search("нейросети")
        assert result.status == STATUS_UNSUPPORTED
        assert result.operation == "search"
        assert "no native public search" in result.message
        assert fetcher.calls == []

    @pytest.mark.asyncio
    async def test_archive_is_unsupported_too(self):
        fetcher = FakeFetcher()
        result = await _adapter(fetcher=fetcher).search("старое",
                                                        operation="archive")
        assert result.status == STATUS_UNSUPPORTED
        assert result.operation == "archive"
        assert fetcher.calls == []


# ── разбор URL / хостов ─────────────────────────────────────────────────────

class TestUrlParsing:
    def test_thread_url_with_focus(self):
        target = parse_dvach_url("https://2ch.hk/b/res/123.html#456")
        assert target is not None
        assert target.kind == "thread"
        assert (target.board, target.thread, target.focus_num) == (
            "b", "123", "456")
        assert target.canonical_url == "https://2ch.hk/b/res/123.html"

    def test_thread_url_legacy_thread_path(self):
        target = parse_dvach_url("https://2ch.su/ai/thread/299474.html")
        assert target is not None and target.kind == "thread"

    def test_board_paths(self):
        for url in ("https://2ch.su/ai/", "https://2ch.su/ai",
                    "https://2ch.su/ai/index.html",
                    "https://2ch.su/ai/catalog.html"):
            target = parse_dvach_url(url)
            assert target is not None and target.kind == "board"
            assert target.board == "ai"

    def test_non_dvach_and_lookalike_hosts_rejected(self):
        assert parse_dvach_url("https://example.com/ai/") is None
        assert is_dvach_url("https://evil2ch.hk/b/res/1.html") is False
        assert is_dvach_url("https://beta.2ch.hk/b/res/1.html") is True
        assert is_dvach_host("2ch.su") is True
