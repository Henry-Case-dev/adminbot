"""LP-12-A — `fetch_article` end-to-end for 2ch (integration).

Проверяет именно контракт инструмента: ссылка на тред 2ch доходит до
dvach-ветки, НЕ уходит в trafilatura/Tavily/Exa, а JSON сохраняет прежнюю
форму (`status,url,source_id,chars,truncated,markdown[,title]`) и никогда
не бросает. Отказы адаптера отображаются в ту же JSON-форму ошибки.
"""
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from services import safe_fetch
from services.social_sources.dvach import DvachAdapter
from services.tool_router import ToolContext, ToolDeps, ToolRouter
from services.web_content_extractor import (
    WebContentExtractionFailedException,
    WebContentExtractor,
)

FIXTURES = Path(__file__).parent / "fixtures" / "social_sources"
BASE = "https://2ch.su"
THREAD_URL = f"{BASE}/api/mobile/v2/after/ai/299474/299474"
INFO_URL = f"{BASE}/api/mobile/v2/info/ai/299474"
ARTICLE_URL = "https://2ch.su/ai/res/299474.html"


def _load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeFetcher:
    def __init__(self, *, text_routes=None, errors=None):
        self.text_routes = dict(text_routes or {})
        self.errors = dict(errors or {})
        self.calls = []

    async def fetch_text(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if url in self.errors:
            raise self.errors[url]
        if url not in self.text_routes:
            raise AssertionError(f"unexpected request: {url}")
        payload = self.text_routes[url]
        return payload if isinstance(payload, str) else json.dumps(
            payload, ensure_ascii=False)

    async def fetch_json(self, url, **kwargs):      # pragma: no cover
        raise AssertionError("unexpected fetch_json in thread test")


def _thread_fetcher(*, thread_payload=None, thread_error=None) -> FakeFetcher:
    routes = {
        INFO_URL: json.dumps(_load("thread_info.json"), ensure_ascii=False),
        THREAD_URL: (thread_payload if thread_payload is not None
                     else json.dumps(_load("thread_299474.json"),
                                     ensure_ascii=False)),
    }
    errors = {THREAD_URL: thread_error} if thread_error is not None else {}
    return FakeFetcher(text_routes=routes, errors=errors)


def _extractor_with(fetcher: FakeFetcher) -> WebContentExtractor:
    extractor = WebContentExtractor(tavily_api_key="tav", exa_api_key="exa")
    extractor._social_adapter = DvachAdapter(fetcher=fetcher)
    return extractor


def _router(extractor: WebContentExtractor) -> ToolRouter:
    return ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(),
                               extractor=extractor))


def _block_cloud(monkeypatch, extractor: WebContentExtractor) -> list:
    calls = []

    async def _boom(*args, **kwargs):
        calls.append(args)
        raise AssertionError("cloud extractor must not be called for 2ch")

    for name in ("_extract_trafilatura", "_extract_tavily", "_extract_exa"):
        monkeypatch.setattr(extractor, name, _boom)
    return calls


def _ctx() -> ToolContext:
    return ToolContext(chat_id=1, query="что пишут в треде?")


class TestFetchArticleDvach:
    @pytest.mark.asyncio
    async def test_thread_reaches_dvach_branch_not_cloud(self, monkeypatch):
        extractor = _extractor_with(_thread_fetcher())
        cloud_calls = _block_cloud(monkeypatch, extractor)
        router = _router(extractor)

        raw = await router._fetch_article({"url": ARTICLE_URL}, _ctx())
        payload = json.loads(raw)

        assert payload["status"] == "ok"
        assert payload["url"] == ARTICLE_URL
        assert payload["source_id"]
        assert payload["provider"] == "dvach"
        assert payload["chars"] == len(payload["markdown"]) > 0
        assert payload["truncated"] in (True, False)
        assert payload["title"] == "2ch /ai/ thread 299474"
        markdown = payload["markdown"]
        assert "## Post 299474" in markdown
        assert "## Post 299475" in markdown
        assert "In reply to: >>299474" in markdown
        assert "2023-05-14T" in markdown
        assert "aiNavInit" not in markdown
        assert "<script" not in markdown.lower()
        assert cloud_calls == []

    @pytest.mark.asyncio
    async def test_legacy_extract_uses_dvach_too(self, monkeypatch):
        extractor = _extractor_with(_thread_fetcher())
        cloud_calls = _block_cloud(monkeypatch, extractor)
        text = await extractor.extract(ARTICLE_URL, 4000)
        assert "## Post 299474" in text
        assert cloud_calls == []
        document = await extractor.extract_document(ARTICLE_URL)
        assert document.provider == "dvach"
        assert "dvach:ok" in document.levels_tried

    @pytest.mark.asyncio
    async def test_missing_thread_returns_json_error_shape(self, monkeypatch):
        payload = {"result": 0,
                   "error": {"code": -3, "message": "Тред не существует."}}
        extractor = _extractor_with(_thread_fetcher(thread_payload=payload))
        _block_cloud(monkeypatch, extractor)
        raw = await _router(extractor)._fetch_article(
            {"url": ARTICLE_URL}, _ctx())
        parsed = json.loads(raw)
        assert parsed["status"] == "error"
        assert parsed["error"] == "extract_failed"
        assert parsed["reason"] == "source_unavailable"
        assert parsed["safe_error_code"] == "not_found"
        assert parsed["retryable"] is False
        assert parsed["url"] == ARTICLE_URL

    @pytest.mark.asyncio
    async def test_destination_blocked_maps_to_blocked_reason(self, monkeypatch):
        error = safe_fetch.SafeFetchError("destination_blocked", "connect",
                                          "actual peer not validated")
        extractor = _extractor_with(_thread_fetcher(thread_error=error))
        _block_cloud(monkeypatch, extractor)
        parsed = json.loads(await _router(extractor)._fetch_article(
            {"url": ARTICLE_URL}, _ctx()))
        assert parsed["status"] == "error"
        assert parsed["reason"] == "destination_blocked"
        assert parsed["safe_error_code"] == "destination_blocked"

    @pytest.mark.asyncio
    async def test_timeout_returns_json_error_and_never_raises(self, monkeypatch):
        error = safe_fetch.SafeFetchError("safe_fetch_timeout", "stream",
                                          "request timeout", retryable=True)
        extractor = _extractor_with(_thread_fetcher(thread_error=error))
        _block_cloud(monkeypatch, extractor)
        parsed = json.loads(await _router(extractor)._fetch_article(
            {"url": ARTICLE_URL}, _ctx()))
        assert parsed["status"] == "error"
        assert parsed["retryable"] is True
        assert parsed["safe_error_code"] == "safe_fetch_timeout"

    def test_extractor_failed_exception_carries_social_error(self):
        from services.social_sources.contract import SocialError
        exc = WebContentExtractionFailedException(
            "dvach", safe_error=SocialError("not_found", "upstream", "x", False))
        assert exc.safe_error.code == "not_found"
