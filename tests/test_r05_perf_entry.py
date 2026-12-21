"""R05-PERF P-01/P-02 server-rendered shell/status contracts (no network)."""
import re
from pathlib import Path

from web.app import APP_VERSION, _CSP_HTML, _file_hash, _html_response, _render_index


def test_rendered_index_early_shell_and_deferred_assets():
    index = _render_index()
    assert "__APP_VERSION__" not in index
    # Ghost/pre-render is first opportunity; Telegram SDK is deferred and versioned.
    assert 'data-boot-ghost' in index
    assert index.index('boot-splash') < index.index('<div id="app"')
    assert re.search(
        r'<script async src="/static/boot-ghost\.js\?v=' + re.escape(APP_VERSION)
        + r'&h=' + _file_hash('web/static/boot-ghost.js') + r'"></script>', index)
    assert re.search(
        r'<script defer src="/static/vendor/telegram-web-app\.js\?v='
        + re.escape(APP_VERSION) + r'&h='
        + _file_hash('web/static/vendor/telegram-web-app.js') + r'"></script>', index)
    assert '<script src="/static/vendor/telegram-web-app.js"></script>' not in index
    assert not re.search(r'<link[^>]+rel="preload"[^>]+as="style"', index)
    # Full CSS starts disabled; app/ghost activates it after critical shell.
    for href, path in (
        ("/static/vendor/tailwind.css", "web/static/vendor/tailwind.css"),
        ("/static/app.css", "web/static/app.css"),
        ("/static/neural/neural.css", "web/static/neural/neural.css"),
    ):
        if href == "/static/app.css":
            # served CSS has __APP_VERSION__ substituted; hash matches rendered bytes
            from web.app import _render_app_css
            import hashlib
            expected = hashlib.sha256(_render_app_css().encode("utf-8")).hexdigest()[:12]
        else:
            expected = _file_hash(path)
        pat = (r'<link rel="stylesheet" href="' + re.escape(href)
               + r'\?v=' + re.escape(APP_VERSION) + r'&h=' + expected
               + r'" disabled media="print" data-boot-style>')
        assert re.search(pat, index), href
    assert index.index('/static/vendor/tailwind.css') < index.index('/static/app.css')
    assert index.index('/static/app.css') < index.index('/static/neural/neural.css')
    # Optional heavy modules are async descriptors with fingerprinted URLs.
    for path in ("web/static/cognitive-map.js", "web/static/cog-visual.js",
                 "web/static/execution_graph.js",
                 "web/static/neural/neural-scene.js",
                 "web/static/vendor/dompurify-3.4.15.min.js"):
        assert re.search(
            r'content="/' + re.escape(path[len("web/"):]) + r'\?v='
            + re.escape(APP_VERSION) + r'&h=' + _file_hash(path) + r'"', index), path
        assert not re.search(r'<script[^>]+src="[^"]+' + re.escape(path[len("web/"):]),
                             index), path
    # Status state contracts: one stale line, local detail retry, total error only.
    assert re.search(
        r'<canvas data-neural-brain width="320" height="280" aria-hidden="true"></canvas>',
        index)
    assert 'data-status-stale-retry' in index
    assert 'data-status-detail-error' in index
    assert 'Не удалось обновить модели' in index
    assert 'Подробности статуса обновятся позже' not in index
    assert 'v-if="statusError && !statusData"' in index
    assert 'v-if="!statusError || statusData"' in index
    assert 'v-if="!statusStaleLine && !statusError"' in index
    assert ':disabled="statusLoading"' in index
    # No inline executable scripts / external resources under CSP.
    assert _html_response(index).headers["content-security-policy"] == _CSP_HTML
    for tag in re.findall(r'<script\b[^>]*>', index, re.I):
        if re.search(r'\ssrc\s*=', tag):
            continue
        assert re.search(r'type\s*=\s*["\']text/x-template["\']', tag, re.I), tag
    assert not re.search(r'<(?:script|link|img|iframe)[^>]+(?:src|href)=["\']https?://',
                         index, re.I)


def test_html_no_store_remains_private():
    resp = _html_response("<html></html>")
    assert resp.headers["cache-control"] == "no-cache, no-store, must-revalidate"
