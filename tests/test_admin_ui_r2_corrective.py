"""ADMIN-UI-R2-CORRECTIVE-01 server contracts: content-hash immutable static
cache and the fast status summary projection. Safe unit checks, no network."""
import asyncio
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.testclient import TestClient as _TC  # noqa: F401

from web.app import (
    APP_VERSION,
    CacheControlStaticFiles,
    _file_hash,
    _html_response,
    _render_index,
    _render_shop,
)


def _client():
    app = FastAPI()
    app.mount("/web", CacheControlStaticFiles(directory="web"), name="web")
    app.mount("/static", CacheControlStaticFiles(directory="web/static"), name="static")
    return TestClient(app)


def test_fingerprint_urls_present_in_index_and_shop():
    index = _render_index()
    shop = _render_shop(index)
    assert "__APP_VERSION__" not in index
    assert "__APP_VERSION__" not in shop
    pat = re.compile(r"\?v=" + re.escape(APP_VERSION) + r"&h=[0-9a-f]{12}\b")
    assert len(pat.findall(index)) >= 10
    assert len(pat.findall(shop)) >= 3
    # exact hash of served asset bytes is embedded
    assert _file_hash("web/app.js") in index
    assert _file_hash("web/static/neural/neural.css") in index


def test_vis_network_preloaded_versioned_and_immutable():
    """R04-05 live-373: vis-network starts fetching at parse via versioned
    content-hash preload (immutable cache), not a lazy no-store late fetch."""
    index = _render_index()
    vis_path = "/static/vendor/vis-network/vis-network.min.js"
    vis_hash = _file_hash("web/static/vendor/vis-network/vis-network.min.js")
    assert vis_hash
    assert '<link rel="preload" as="script"' in index
    assert "data-cog-vis-preload" in index
    url = f"{vis_path}?v={APP_VERSION}&h={vis_hash}"
    assert url in index
    assert index.index(url) < index.index("/web/app.js?v=")
    # The lazy JS URL fallback remains self-host; preload supplies the same
    # versioned/fingerprinted href in production (no external CDN).
    assert "unpkg.com/vis-network" not in index
    assert "cdn.jsdelivr.net/npm/vis-network" not in index
    c = _client()
    exact = c.get(url)
    wrong = c.get(f"{vis_path}?v={APP_VERSION}&h=000000000000")
    plain = c.get(f"{vis_path}?v={APP_VERSION}")
    assert exact.status_code == 200 and len(exact.content) > 100000
    assert exact.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert wrong.headers["cache-control"] == "no-cache, no-store, must-revalidate"
    assert plain.headers["cache-control"] == "no-cache, no-store, must-revalidate"


def test_immutable_only_for_matching_content_hash():
    c = _client()
    css_hash = _file_hash("web/static/neural/neural.css")
    js_hash = _file_hash("web/app.js")
    for path, h in [("/static/neural/neural.css", css_hash),
                    ("/web/app.js", js_hash)]:
        plain = c.get(path + "?v=1")
        exact = c.get(path + "?v=1&h=" + h)
        wrong = c.get(path + "?v=1&h=000000000000")
        assert plain.status_code == 200
        assert exact.status_code == 200
        assert wrong.status_code == 200
        assert plain.headers["cache-control"] == "no-cache, no-store, must-revalidate"
        assert wrong.headers["cache-control"] == "no-cache, no-store, must-revalidate"
        assert exact.headers["cache-control"] == "public, max-age=31536000, immutable"
    html = _html_response("<html></html>")
    assert html.headers["cache-control"] == "no-cache, no-store, must-revalidate"
    # Mutable HTML documents are never immutable, even with an exact `h`.
    shop_hash = _file_hash("web/shop.html")
    shop_html = c.get("/web/shop.html?h=" + shop_hash)
    assert shop_html.status_code == 200
    assert shop_html.headers["cache-control"] == "no-cache, no-store, must-revalidate"
    index_hash = _file_hash("web/index.html")
    idx_html = c.get("/web/index.html?h=" + index_hash)
    assert idx_html.headers["cache-control"] == "no-cache, no-store, must-revalidate"


def test_quick_status_projection_skips_heavy_and_probes():
    try:
        from services import status_service as ss
    except Exception as exc:  # dependency gap in a reviewer container
        import pytest
        pytest.skip("status_service deps unavailable: %s" % exc)
    svc = ss.StatusService()
    svc.llm_registry = lambda: []

    async def boom(*a, **k):
        raise AssertionError("heavy/probe path must not run in quick projection")

    svc.permsoc_telemetry = boom
    svc.random_source_snapshot = boom
    svc._quantum_snapshot = boom
    svc.experience_snapshot = boom
    svc.intent_snapshot = boom
    out = asyncio.run(svc.build_snapshot(None, quick=True))
    # Projection marker is added only by the summary endpoint, preserving the
    # existing /api/status response key set.
    assert "projection" not in out
    assert out["permsoc"]["pending"] is True
    assert out["uptime"]["buckets"] == []
    assert out["context"]["source"] in ("global", "account", "chat")
    for key in ("random", "quantum", "experience", "intents"):
        assert out[key] is None
    assert out["bot"]["version"] == svc.version
    assert "generated_at" in out["uptime"]
    assert "server" in out and "llm" in out
