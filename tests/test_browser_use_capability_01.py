"""BROWSER-USE-CAPABILITY-01 — universal headless browsing capability.

The capability is exercised through the real capability catalog, ToolRouter,
tool loop / Action Router plan binding, media store, send_media and the
existing durable/free-task scheduler.  Real public pages (example.com with its
dynamic JS, MDN learning-area can-store with fetch-driven DOM, httpbin form
page, W3C ARIA table example) are used for browser behaviour; only external
Telegram delivery and the Vision provider boundary are isolated doubles where
noted.  No product logic is monkeypatched to pass acceptance.
"""
from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import pytest_asyncio

from services import (
    action_policy,
    browser_use,
    capability_catalog as catalog,
    capability_registry as caps,
    direct_capabilities as direct,
    direct_execution,
    direct_l1 as l1,
    free_tasks,
    hot_config as hot,
    managed_directives as md,
    mca_gates,
    mca_vision,
    media_artifacts,
    postgen_vision,
    self_capability_truth as sct,
    tool_schemas,
    tool_result,
)
from services.llm_client import LLMChatResult, LLMToolCall
from services.tool_loop import chat_with_tools
from services.tool_router import ToolContext, ToolDeps, ToolRouter

CHAT = -1001234567890
OTHER_CHAT = -1009999999999
USER = 7001
OWNER = 9001
NOW = 1_700_000_000
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII=")
PNG_URL = "https://httpbin.org/image/png"


class _GateCache:
    def __init__(self, values):
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)

    async def get_chat_params(self, chat_id):
        return {}


class _FakeBot:
    def __init__(self, *, fail_photo=False):
        self.sent_text = []
        self.sent_media = []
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

    async def send_document(self, chat_id, document, **kwargs):
        return await self.send_photo(chat_id, document, **kwargs)


class _FinalLLM:
    def __init__(self, text="готово"):
        self.text = text
        self.messages = []

    async def generate_chat(self, messages, **kwargs):
        self.messages.append(messages)
        return LLMChatResult(content=self.text, tool_calls=None,
                             finish_reason="stop")

    async def generate(self, messages, **kwargs):
        return "plain"


def _router(*, bot=None, db=None):
    return ToolRouter(ToolDeps(
        search=MagicMock(), memory=MagicMock(), db=db, downloader=None))
    # bot is passed through ToolContext, not ToolDeps


def _ctx(*, bot=None, query="q", chat_id=CHAT, user_id=USER,
         external=False, run_id="b01-run"):
    return ToolContext(
        chat_id, query, bot=bot, user_id=user_id, run_id=run_id,
        external_media_required=bool(external))


def _active_all():
    return set(t["function"]["name"] for t in tool_schemas.active_tools())


def _has_browser() -> bool:
    return browser_use.available()


def _vision_state(enabled=True):
    return mca_vision.EffectiveVisionState(
        requested=True, effective_enabled=enabled, reason="vision_ok",
        visible_reason="Распознавание работает", source="dedicated",
        model="vlm-x", base_url="https://vision.example/v1",
        capability="ok", config_revision="rev-1")


@pytest_asyncio.fixture()
async def live_browser():
    try:
        yield
    finally:
        await browser_use.shutdown()


@pytest.fixture(autouse=True)
def _clean_capability_caches():
    caps.reset_cache()
    sct.invalidate_static_cache()
    yield
    caps.reset_cache()
    sct.invalidate_static_cache()


# ═══════════════════════════════════════════════════════════════════════════
# 1. Canonical registration, contracts, availability and self/Planner view
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_capability_declared_through_catalog_and_visible_to_runtime():
    decl = catalog.declaration_for("browser_use")
    assert decl is not None
    assert decl.tool_name == "browser"
    assert decl.auth_class == "external_read"
    assert decl.effect == "read"
    assert decl.category == "external_read"
    assert decl.composable is True
    assert decl.purpose
    assert decl.result_semantics
    names = [t["function"]["name"] for t in tool_schemas.TOOL_CALLING_TOOLS]
    assert names[31] == "browser"
    assert names[32:] == ["render_chart", "linked_chat"]
    active_names = [t["function"]["name"]
                    for t in tool_schemas.active_tools()]
    assert ("browser" in active_names) == _has_browser()
    assert direct.capability_for_tool("browser") == "browser_use"
    assert direct.CAPABILITY_TOOLS["browser_use"] == ("browser",)
    assert "browser_use" in direct.CAPABILITY_LABELS
    classification = action_policy.classify_tool("browser")
    assert classification.known is True
    assert classification.auth_class == caps.AUTH_EXTERNAL_READ
    assert classification.auth_class not in action_policy.GRANT_AUTH_CLASSES
    assert tool_result.category_for("browser") == "external_read"
    assert tool_result.is_idempotent("browser") is False
    meta = caps.CAPABILITY_METADATA["browser_use"]
    assert meta["auth_class"] == decl.auth_class
    assert meta["effect"] == decl.effect
    state = await caps.resolve("browser_use", CHAT, use_cache=False)
    assert state.status == (caps.STATUS_READY if _has_browser()
                            else caps.STATUS_DISABLED)
    assert state.tool_name == ("browser" if _has_browser() else "")
    # Shared loop/free-task policy derives from the same declaration.
    assert md.is_safe_loop_tool("browser") is True
    assert md.is_free_loop_tool("browser") is True
    # L1 context automatically includes the catalog contract meaning; no
    # hand-written prompt list was added.
    context = l1.build_l1_context(
        query="открой сайт", capabilities=("browser_use",))
    assert "browser_use" in context
    assert "Браузер" in context or "headless browser" in context
    # SelfModel truth projection knows its contract/authorization/output.
    truth = await sct.build_truth(chat_id=CHAT, viewer_user_id=OWNER)
    view = truth.view("browser_use")
    assert view is not None
    assert view.handler["registered"] is True
    assert view.invocation["tools"][0]["name"] == "browser"
    assert view.authorization["auth_class"] == "external_read"
    assert "artifact" in view.result["kinds"]


@pytest.mark.asyncio
async def test_capability_schema_actions_and_derivation_contract():
    schema = next(t for t in tool_schemas.TOOL_CALLING_TOOLS
                  if t["function"]["name"] == "browser")
    params = schema["function"]["parameters"]
    assert params["additionalProperties"] is False
    assert params["required"] == ["action"]
    assert params["properties"]["action"]["enum"] == [
        "open", "text", "elements", "scroll", "click", "fill", "press",
        "screenshot", "analyze", "close"]
    desc = schema["function"]["description"]
    assert "screenshot" in desc and "send_media" in desc
    assert "execute_web_search" in desc
    assert "never substitute" in desc
    assert not any("\u0400" <= ch <= "\u04ff" for ch in desc)
    plan = l1.normalize_l1_plan({
        "action": "reply", "capabilities_needed": ["browser_use"],
        "capability_arguments": {
            "browser_use": {"action": "open",
                            "url": "https://example.com"}}})
    steps, limitations = direct_execution.derive_simple_steps(
        plan, query="открой example.com", announced=_active_all())
    assert len(steps) == 1
    assert steps[0]["tool"] == "browser"
    assert steps[0]["arguments"]["action"] == "open"
    assert not limitations.unsupported
    # Without model-selected arguments the adaptive orchestrator receives the
    # schema instead of a guessed URL/operation.
    plan2 = l1.normalize_l1_plan({
        "action": "reply", "capabilities_needed": ["browser_use"]})
    steps2, limitations2 = direct_execution.derive_simple_steps(
        plan2, query="открой сайт", announced=_active_all())
    assert steps2 == []
    assert any(item["reason"] == "needs_model_arguments"
               for item in limitations2.unsupported)


@pytest.mark.asyncio
async def test_free_task_builds_loop_with_browser_capability(tmp_path):
    from services.database import DatabaseService
    db = DatabaseService(str(tmp_path / "free-browser.db"))
    await db.initialize()
    try:
        active = tuple(_active_all())
        free_tasks.setup(db, executor=md._default_executor,
                         active_tools=lambda chat_id: active,
                         clock=lambda: NOW)
        sample = SimpleNamespace(
            free_task=l1.FreeTask(
                needed=True, kind=l1.FREE_TASK_COMPOSITE, text="",
                goal="открой страницу и проверь", capabilities=("browser_use",)),
            capabilities_needed=("browser_use",), final_goal="проверить")
        steps = await free_tasks.build_steps(
            sample.free_task, sample, chat_id=CHAT)
        assert steps and steps[0]["action"] == "loop"
        assert steps[0]["tools"] == ["browser"]
    finally:
        free_tasks.reset()
        await db.close()


# ═══════════════════════════════════════════════════════════════════════════
# 2. Security isolation: public-only network, no local files/profile/cookies
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_public_only_guard_blocks_local_internal_files_and_credentials(
        live_browser):
    router = _router()
    ctx = _ctx()
    blocked_cases = [
        ("http://127.0.0.1:8799/", "destination_blocked"),
        ("http://localhost/", "destination_blocked"),
        ("http://[::1]/", "destination_blocked"),
        ("http://10.0.0.1/", "destination_blocked"),
        ("http://192.168.1.1/", "destination_blocked"),
        ("http://169.254.169.254/latest/meta-data/",
         "metadata_endpoint_blocked"),
        ("http://localtest.me/", "destination_blocked"),
        ("file:///etc/passwd", "scheme_not_allowed"),
        ("ftp://example.com/file", "scheme_not_allowed"),
        ("http://user:password@example.com/", "credentials_in_url"),
    ]
    for url, expected_reason in blocked_cases:
        out = json.loads(await router.dispatch(
            "browser", {"action": "open", "url": url}, ctx))
        assert out["status"] == "error", (url, out)
        assert out["reason"] == expected_reason, (url, out)
    # No screenshot can be substituted after a blocked source.
    out = json.loads(await router.dispatch(
        "browser", {"action": "screenshot"}, ctx))
    assert out["status"] == "error"
    assert out["reason"] == "no_session"


@pytest.mark.asyncio
async def test_route_guard_blocks_non_http_and_private_requests():
    manager = browser_use._BrowserManager()
    session = SimpleNamespace(blocked_reason="", last_block_reason="",
                              blocked_count=0)

    class _Route:
        def __init__(self):
            self.aborted = []
            self.continued = 0

        async def abort(self, reason):
            self.aborted.append(reason)

        async def continue_(self):
            self.continued += 1

    class _Request:
        def __init__(self, url, *, nav=False, rt="document"):
            self.url = url
            self._nav = nav
            self.resource_type = rt

        def is_navigation_request(self):
            return self._nav

    for url, nav, rt in (
            ("http://127.0.0.1/", True, "document"),
            ("http://169.254.169.254/latest/meta-data/", True, "document"),
            ("http://10.1.2.3/private", False, "xhr"),
            ("file:///etc/passwd", True, "document"),
            ("chrome://settings/", True, "document"),
            ("data:text/html,<h1>x</h1>", True, "document")):
        route = _Route()
        await manager._route_handler(
            route, _Request(url, nav=nav, rt=rt), session)
        assert route.aborted, url
        assert route.continued == 0, url
    # Non-navigation data/blob subresources are page-local and allowed.
    for url in ("data:image/png;base64,AA==",
                "blob:https://example.com/abc"):
        route = _Route()
        await manager._route_handler(
            route, _Request(url, nav=False, rt="image"), session)
        assert route.continued == 1 and not route.aborted, url
    # A public literal request is allowed by the route guard.
    route = _Route()
    await manager._route_handler(
        route, _Request("https://1.1.1.1/", nav=True), session)
    assert route.continued == 1 and not route.aborted


@pytest.mark.asyncio
async def test_fresh_incognito_context_has_no_persisted_cookies_or_chat_leak(
        live_browser):
    router = _router()
    ctx_a = _ctx(chat_id=CHAT, query="куки")
    out = json.loads(await router.dispatch(
        "browser", {"action": "open",
                    "url": "https://httpbin.org/cookies"}, ctx_a))
    assert out["status"] == "ok"
    text = json.loads(await router.dispatch(
        "browser", {"action": "text"}, ctx_a))
    assert '"cookies": {}' in text["text"]
    # Set a cookie inside this incognito context (public test endpoint).
    out = json.loads(await router.dispatch(
        "browser", {"action": "open",
                    "url": "https://httpbin.org/cookies/set?bu=public-test"},
        ctx_a))
    assert out["status"] == "ok"
    text = json.loads(await router.dispatch(
        "browser", {"action": "text"}, ctx_a))
    assert '"bu": "public-test"' in text["text"]
    # Close destroys the isolated context; a new one starts clean (never a
    # persistent profile, production cookies or the Telegram E2E profile).
    closed = json.loads(await router.dispatch(
        "browser", {"action": "close"}, ctx_a))
    assert closed["closed"] is True
    out = json.loads(await router.dispatch(
        "browser", {"action": "open",
                    "url": "https://httpbin.org/cookies"}, ctx_a))
    assert out["status"] == "ok"
    text = json.loads(await router.dispatch(
        "browser", {"action": "text"}, ctx_a))
    assert '"cookies": {}' in text["text"]
    # Another chat has its own context and cannot address chat A's session.
    ctx_b = _ctx(chat_id=OTHER_CHAT, query="другая")
    out_b = json.loads(await router.dispatch(
        "browser", {"action": "open",
                    "url": "https://httpbin.org/html"}, ctx_b))
    assert out_b["status"] == "ok"
    out_text_b = json.loads(await router.dispatch(
        "browser", {"action": "text"}, ctx_b))
    assert "Moby-Dick" in out_text_b["text"]
    out_a = json.loads(await router.dispatch(
        "browser", {"action": "open",
                    "url": "https://httpbin.org/cookies"}, ctx_a))
    assert out_a["status"] == "ok"
    text_a = json.loads(await router.dispatch(
        "browser", {"action": "text"}, ctx_a))
    assert '"cookies": {}' in text_a["text"]
    foreign = json.loads(await router.dispatch(
        "browser", {"action": "text",
                    "session": out_b["session_id"]}, ctx_a))
    assert foreign["status"] == "error"
    assert foreign["reason"] == "session_out_of_scope"


# ═══════════════════════════════════════════════════════════════════════════
# 3. Real public pages: static + dynamic JS, DOM/text, scroll, links,
#    accessible interaction, viewport/full-page/element PNG/JPEG screenshots
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_real_public_static_dynamic_text_elements_scroll_and_element(
        live_browser):
    router = _router()
    ctx = _ctx(query="открой example")
    out = json.loads(await router.dispatch(
        "browser", {"action": "open", "url": "https://example.com",
                    "wait_ms": 600}, ctx))
    assert out["status"] == "ok"
    assert out["http_status"] == 200
    assert out["title"] == "Example Domain"
    assert out["session_id"]
    # Dynamic JavaScript (/s.js) injected localized paragraphs and a link.
    text = json.loads(await router.dispatch(
        "browser", {"action": "text"}, ctx))
    assert text["status"] == "ok"
    assert "This domain is for use in documentation examples" in text["text"]
    assert "Данный домен предназначен для использования" in text["text"]
    elements = json.loads(await router.dispatch(
        "browser", {"action": "elements"}, ctx))
    links = [e for e in elements["elements"] if e["role"] == "link"]
    assert any("Learn more" in e["name"]
               and "iana.org/help/example-domains" in e.get("href", "")
               for e in links)
    # Scroll on a long real public page.
    long_out = json.loads(await router.dispatch(
        "browser", {"action": "open",
                    "url": ("https://mdn.github.io/learning-area/javascript/"
                            "apis/fetching-data/can-store/"),
                    "wait_for": "main section"}, ctx))
    assert long_out["status"] == "ok"
    scroll = json.loads(await router.dispatch(
        "browser", {"action": "scroll", "direction": "down",
                    "pixels": 500}, ctx))
    assert scroll["status"] == "ok"
    assert scroll["scroll_y"] > 0
    bottom = json.loads(await router.dispatch(
        "browser", {"action": "scroll", "direction": "bottom"}, ctx))
    assert bottom["status"] == "ok" and bottom["at_bottom"] is True
    top = json.loads(await router.dispatch(
        "browser", {"action": "scroll", "direction": "top"}, ctx))
    assert top["status"] == "ok" and top["at_top"] is True
    # Follow a public link via accessible role/name and verify navigation.
    links_page = json.loads(await router.dispatch(
        "browser", {"action": "open",
                    "url": "https://httpbingo.org/links/5/0"}, ctx))
    assert links_page["status"] == "ok"
    clicked = json.loads(await router.dispatch(
        "browser", {"action": "click", "role": "link", "name": "1",
                    "wait_ms": 100}, ctx))
    assert clicked["status"] == "ok"
    assert clicked["navigation_changed"] is True
    assert clicked["url"].endswith("/links/5/1")
    # Ambiguous target is reported honestly, never guessed.
    amb = json.loads(await router.dispatch(
        "browser", {"action": "text", "selector": "a"}, ctx))
    assert amb["status"] == "error"
    assert amb["reason"] == "ambiguous_element"


@pytest.mark.asyncio
async def test_real_public_js_dom_form_interaction_and_table_element(
        live_browser, monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    router = _router()
    ctx = _ctx(query="проверь магазин")
    out = json.loads(await router.dispatch(
        "browser", {"action": "open",
                    "url": ("https://mdn.github.io/learning-area/javascript/"
                            "apis/fetching-data/can-store/"),
                    "wait_for": "main section"}, ctx))
    assert out["status"] == "ok"
    # Initial products are fetched and rendered dynamically by page JS.
    before = json.loads(await router.dispatch(
        "browser", {"action": "text"}, ctx))
    assert "Baked beans" in before["text"]
    assert "Hot dogs" in before["text"]
    # Accessible role/name fill + click filter JS updates the DOM.
    fill = json.loads(await router.dispatch(
        "browser", {"action": "fill", "role": "textbox",
                    "name": "Enter search term:", "value": "beans"}, ctx))
    assert fill["status"] == "ok"
    pressed = json.loads(await router.dispatch(
        "browser", {"action": "press", "selector": "#searchTerm",
                    "key": "Tab"}, ctx))
    assert pressed["status"] == "ok"
    click = json.loads(await router.dispatch(
        "browser", {"action": "click", "role": "button",
                    "name": "Filter results", "wait_ms": 900}, ctx))
    assert click["status"] == "ok"
    filtered = json.loads(await router.dispatch(
        "browser", {"action": "text"}, ctx))
    assert "Baked beans" in filtered["text"]
    assert "Kidney beans" in filtered["text"]
    assert "Hot dogs" not in filtered["text"]
    elements = json.loads(await router.dispatch(
        "browser", {"action": "elements"}, ctx))
    images = [e for e in elements["elements"] if e["role"] == "img"]
    assert images and all(e.get("src") for e in images)
    # Element screenshot of a chart/table region on a real public page.
    table_open = json.loads(await router.dispatch(
        "browser", {"action": "open",
                    "url": ("https://www.w3.org/WAI/ARIA/apg/patterns/"
                            "table/examples/table/")}, ctx))
    assert table_open["status"] == "ok"
    table_elements = json.loads(await router.dispatch(
        "browser", {"action": "elements"}, ctx))
    assert any(e.get("role") == "table" or e.get("tag") == "table"
               for e in table_elements["elements"])
    shot = json.loads(await router.dispatch(
        "browser", {"action": "screenshot", "scope": "element",
                    "role": "table", "name": "Students"}, ctx))
    assert shot["status"] == "ok"
    art = shot["artifact"]
    assert art["origin"] == "web_screenshot"
    loaded = media_artifacts.load_artifact(art["asset_id"], chat_id=CHAT)
    assert loaded is not None and Path(loaded.path).is_file()
    data = Path(loaded.path).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    mime, width, height = mca_vision.sniff_image(data)
    assert mime == "image/png" and width > 0 and height > 0


@pytest.mark.asyncio
async def test_real_public_screenshots_valid_png_jpeg_and_send_media_origin(
        live_browser, monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    bot = _FakeBot()
    router = _router()
    ctx = _ctx(bot=bot, query="сделай скриншот")
    out = json.loads(await router.dispatch(
        "browser", {"action": "open", "url": "https://example.com",
                    "wait_ms": 500}, ctx))
    assert out["status"] == "ok"
    view = json.loads(await router.dispatch(
        "browser", {"action": "screenshot", "scope": "viewport"}, ctx))
    assert view["status"] == "ok"
    full = json.loads(await router.dispatch(
        "browser", {"action": "screenshot", "scope": "full_page",
                    "format": "jpeg"}, ctx))
    assert full["status"] == "ok"
    elem = json.loads(await router.dispatch(
        "browser", {"action": "screenshot", "scope": "element",
                    "selector": "body > a"}, ctx))
    assert elem["status"] == "ok"
    for shot, expected_mime in ((view, "image/png"), (full, "image/jpeg"),
                                (elem, "image/png")):
        artifact = shot["artifact"]
        assert artifact["origin"] == "web_screenshot"
        loaded = media_artifacts.load_artifact(
            artifact["asset_id"], chat_id=CHAT)
        assert loaded is not None and loaded.origin == "web_screenshot"
        data = Path(loaded.path).read_bytes()
        mime, w, h = mca_vision.sniff_image(data)
        assert mime == expected_mime and w > 0 and h > 0
        assert media_artifacts.validate_media_file(
            loaded.path, filename=loaded.filename,
            declared_mime=expected_mime) == (expected_mime, "photo")
    # Existing send_media delivers the actual screenshot bytes and reports the
    # web_screenshot provenance distinct from chat/external/generated media.
    sent = json.loads(await router.dispatch(
        "send_media",
        {"media": view["artifact"]["asset_id"], "source": "artifact",
         "caption": "Скриншот страницы"}, ctx))
    assert sent["status"] == "success", sent
    assert sent["origin"] == "web_screenshot"
    assert len(bot.sent_media) == 1
    assert bot.sent_media[0][1] == Path(
        media_artifacts.load_artifact(
            view["artifact"]["asset_id"], chat_id=CHAT).path).read_bytes()
    sent_jpeg = json.loads(await router.dispatch(
        "send_media",
        {"media": full["artifact"]["asset_id"], "source": "artifact"}, ctx))
    assert sent_jpeg["status"] == "success", sent_jpeg
    assert len(bot.sent_media) == 2
    # Existing external image download+send (real public image URL) keeps its
    # own distinct external_download origin.
    monkeypatch.setattr(hot, "_cache", _GateCache(
        {"flags.download_enabled": True}))
    fetched = json.loads(await router.dispatch(
        "fetch_media", {"url": PNG_URL, "source": "link"}, ctx))
    assert fetched["status"] == "ok", fetched
    assert fetched["origin"] == "external_download"
    assert fetched["artifact"]["mime"] == "image/png"
    sent_ext = json.loads(await router.dispatch(
        "send_media",
        {"media": fetched["artifact"]["asset_id"], "source": "artifact"},
        ctx))
    assert sent_ext["status"] == "success"
    assert sent_ext["origin"] == "external_download"
    assert len(bot.sent_media) == 3
    assert media_artifacts.ORIGIN_WEB_SCREENSHOT != \
        media_artifacts.ORIGIN_EXTERNAL_DOWNLOAD != \
        media_artifacts.ORIGIN_GENERATED != \
        media_artifacts.ORIGIN_CHAT_HISTORY


# ═══════════════════════════════════════════════════════════════════════════
# 4. Action Router composite flow + Vision + source-grounding honesty
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_action_router_composite_screenshot_send_media_and_vision(
        live_browser, monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    bot = _FakeBot()
    router = _router()
    captured = {}

    async def fake_state(chat_id=None):
        return _vision_state(True)

    async def fake_analyze(image, *, chat_id, route=None, transport=None,
                           correlation_id=None, pg_pool=None,
                           budget_seconds=None):
        captured["bytes"] = bytes(image.data)
        captured["mime"] = image.mime
        captured["chat_id"] = chat_id
        return mca_vision.VisionAnalysis(
            "ready",
            [{"text": "Example Domain",
              "channel": mca_vision.UNTRUSTED_DATA_CHANNEL}],
            "Страница с заголовком Example Domain", [], 0.9)

    monkeypatch.setattr(mca_vision, "resolve_effective_state", fake_state)
    monkeypatch.setattr(mca_vision, "analyze_adaptive", fake_analyze)
    ctx = _ctx(bot=bot, query="открой страницу и покажи скриншот",
               external=True, run_id="composite-browser")
    schemas = [t for t in tool_schemas.active_tools()
               if t["function"]["name"] in ("browser", "send_media")]
    plan = [
        {"step_id": "open", "tool": "browser",
         "arguments": {"action": "open", "url": "https://example.com",
                       "wait_ms": 500}},
        {"step_id": "shot", "tool": "browser",
         "arguments": {"action": "screenshot", "scope": "viewport"}},
        {"step_id": "send", "tool": "send_media", "arguments": {},
         "bind": {"media": {"from_step": "shot", "output": "artifact"}}},
        {"step_id": "vision", "tool": "browser",
         "arguments": {"action": "analyze"},
         "bind": {"artifact": {"from_step": "shot", "output": "artifact"}}},
    ]
    llm = _FinalLLM("итог")
    out = await chat_with_tools(
        llm, [{"role": "user", "content": "покажи скриншот"}],
        tools=schemas, router=router, ctx=ctx, tool_plan=plan)
    assert str(out) == "итог"
    statuses = [(r["tool"], r["status"]) for r in ctx.tool_results]
    assert statuses == [("browser", "ok"), ("browser", "ok"),
                        ("send_media", "ok"), ("browser", "ok")]
    assert len(bot.sent_media) == 1
    sent_bytes = bot.sent_media[0][1]
    assert sent_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    assert captured.get("bytes") == sent_bytes
    assert captured.get("mime") == "image/png"
    vision_result = ctx.tool_results[3]["data"]
    assert vision_result["status"] == "ok"
    assert vision_result["vision"]["status"] == "ready"
    assert "Example Domain" in vision_result["text"]
    assert vision_result["origin"] == "web_screenshot"
    # The screenshot artifact is fresh in this turn, so the external-media
    # grounding accepts it while history substitution stays forbidden.
    assert ctx.tool_results[1]["data"]["origin"] == "web_screenshot"


@pytest.mark.asyncio
async def test_search_then_browser_screenshot_through_unified_tool_phase(
        live_browser, monkeypatch, tmp_path):
    """Existing web search + browser + send_media compose via run_tool_phase."""
    import re
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))

    class _Search:
        def __init__(self):
            self.queries = []

        async def search(self, query, **kwargs):
            self.queries.append(query)
            return ("1. Example Domain — официальный пример: "
                    "https://example.com/ — описание страницы.")

    search = _Search()
    bot = _FakeBot()
    router = ToolRouter(ToolDeps(search=search, memory=MagicMock()))
    ctx = _ctx(bot=bot, query="найди информацию про Example Domain и покажи "
                              "скриншот источника")

    class _Orch:
        def __init__(self):
            self.calls = 0

        async def generate(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return json.dumps({
                    "action": "call_tool", "tool": "browser",
                    "arguments": {"action": "open",
                                  "url": "https://example.com",
                                  "wait_ms": 300},
                    "reason": "open_source", "evidence_goal": "source page"})
            if self.calls == 2:
                return json.dumps({
                    "action": "call_tool", "tool": "browser",
                    "arguments": {"action": "screenshot",
                                  "scope": "viewport"},
                    "reason": "capture_source", "evidence_goal": "screenshot"})
            if self.calls == 3:
                body = str(messages[-1].get("content") or "")
                found = re.search(r"med_[0-9a-f]{32}", body)
                asset_id = found.group(0) if found else ""
                return json.dumps({
                    "action": "call_tool", "tool": "send_media",
                    "arguments": {"media": asset_id,
                                  "source": "artifact"},
                    "reason": "deliver_screenshot", "evidence_goal": "attach"})
            return json.dumps({"action": "finish", "reason": "done"})

        async def generate_chat(self, messages, **kwargs):
            return LLMChatResult(content="итог", tool_calls=None,
                                 finish_reason="stop")

    plan = l1.normalize_l1_plan({
        "action": "reply",
        "knowledge_origin": "open_world", "search_intent": "required",
        "capabilities_needed": ["web_search", "browser_use", "send_media"],
        "confidence": 0.9})
    schemas = [t for t in tool_schemas.active_tools()
               if t["function"]["name"] in (
                   "execute_web_search", "browser", "send_media")]
    llm = _Orch()
    result = await direct_execution.run_tool_phase(
        plan=plan, router=router, ctx=ctx,
        query="найди информацию про Example Domain и покажи скриншот источника",
        chat_id=CHAT, correlation_id="search-browser-composite",
        tool_schemas=schemas, llm=llm, emit_trace=False)
    assert result.raw is not None
    assert search.queries, "existing search mechanism was not used"
    assert llm.calls >= 4
    assert len(bot.sent_media) == 1
    assert bot.sent_media[0][1][:8] == b"\x89PNG\r\n\x1a\n"
    statuses = [(r.get("tool"), r.get("status"))
                for r in result.raw.tool_results if not r.get("duplicate")]
    assert ("execute_web_search", "ok") in statuses
    assert ("browser", "ok") in statuses
    assert ("send_media", "ok") in statuses


@pytest.mark.asyncio
async def test_unavailable_source_and_vision_are_truthful_no_substitution(
        live_browser, monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    bot = _FakeBot()
    router = _router()
    # Existing saved history image must not be substituted for an external
    # request when the requested external source is unavailable.
    history = await media_artifacts.persist_bytes_async(
        CHAT, PNG, filename="old-history.png", mime="image/png",
        kind="photo", origin=media_artifacts.ORIGIN_CHAT_HISTORY)
    ctx_ext = _ctx(bot=bot, query="найди картинку в интернете",
                   external=True)
    failed_open = json.loads(await router.dispatch(
        "browser", {"action": "open", "url": "https://httpbin.org/status/404"},
        ctx_ext))
    assert failed_open["status"] == "error"
    assert failed_open["reason"] == "http_error"
    assert failed_open.get("http_status") == 404
    no_shot = json.loads(await router.dispatch(
        "browser", {"action": "screenshot"}, ctx_ext))
    assert no_shot["status"] == "error"
    assert no_shot["reason"] == "no_session"
    blocked = json.loads(await router.dispatch(
        "send_media", {"media": history.asset_id, "source": "artifact"},
        ctx_ext))
    assert blocked["status"] == "error"
    assert blocked["reason"] == "source_mismatch"
    assert bot.sent_media == []
    # Intentional old-media resend remains fully available without an
    # external-source requirement.
    ctx_history = _ctx(bot=bot, query="перешли старое фото",
                       external=False)
    resent = json.loads(await router.dispatch(
        "send_media", {"media": history.asset_id, "source": "artifact"},
        ctx_history))
    assert resent["status"] == "success"
    assert len(bot.sent_media) == 1 and bot.sent_media[0][1] == PNG
    # Vision disabled is reported honestly on analyze and screenshot+analyze;
    # the screenshot itself remains a real artifact.
    monkeypatch.setattr(mca_gates, "vision_enabled", lambda: False)
    out = json.loads(await router.dispatch(
        "browser", {"action": "open", "url": "https://example.com",
                    "wait_ms": 300}, ctx_history))
    assert out["status"] == "ok"
    shot = json.loads(await router.dispatch(
        "browser", {"action": "screenshot", "analyze": True}, ctx_history))
    assert shot["status"] == "ok"
    assert shot["vision"]["status"] == postgen_vision.STATUS_OFF
    analyzed = json.loads(await router.dispatch(
        "browser", {"action": "analyze"}, ctx_history))
    assert analyzed["status"] == "error"
    assert analyzed["reason"] in ("vision_disabled", "vision_off")
    assert "visual_description" not in analyzed or not analyzed.get(
        "text")


# ═══════════════════════════════════════════════════════════════════════════
# 5. Existing durable/free-task scheduler executes a periodic public check
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_periodic_public_page_check_uses_existing_directive_scheduler(
        live_browser, monkeypatch, tmp_path):
    from services.database import DatabaseService
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    database = DatabaseService(str(tmp_path / "periodic-browser.db"))
    await database.initialize()

    class _LoopLLM:
        async def generate_chat(self, messages, **kwargs):
            tool_msgs = [m for m in messages if m.get("role") == "tool"]
            if len(tool_msgs) == 0:
                return LLMChatResult(
                    content=None,
                    tool_calls=[LLMToolCall(
                        id="b-open", name="browser",
                        arguments=json.dumps({
                            "action": "open",
                            "url": "https://example.com",
                            "wait_ms": 300}))],
                    finish_reason="tool_calls")
            if len(tool_msgs) == 1:
                return LLMChatResult(
                    content=None,
                    tool_calls=[LLMToolCall(
                        id="b-text", name="browser",
                        arguments=json.dumps({"action": "text"}))],
                    finish_reason="tool_calls")
            body = "\n".join(str(m.get("content") or "") for m in tool_msgs)
            text = ("Проверка страницы: Example Domain"
                    if "Example Domain" in body else "Страница не прочитана")
            return LLMChatResult(content=text, tool_calls=None,
                                 finish_reason="stop")

        async def generate(self, messages, **kwargs):
            return "plain"

    try:
        router = _router(db=database)
        sent = []

        async def sender(chat_id, text, reply_to=None):
            sent.append((int(chat_id), str(text), reply_to))
            return 500 + len(sent)

        executor = md.build_tool_executor(
            router, None, sender=sender, db=database, llm=_LoopLLM())
        runner = md.DirectiveRunner(
            database, executor=executor, worker_id="periodic-browser",
            clock=lambda: NOW)
        created = await md.create_free_directive(
            database, owner_user_id=OWNER, chat_id=CHAT,
            steps=[{"action": "loop",
                    "goal": "открой https://example.com и проверь заголовок",
                    "tools": ["browser"]}],
            trigger={"kind": md.TRIGGER_INTERVAL, "every": 60},
            source_text="Каждую минуту проверяй публичную страницу",
            indefinite=True, now=NOW)
        assert created.ok, created.reason_code
        first = await runner.run_due(now=NOW + 60)
        assert len(first) == 1 and first[0].ok, first
        assert sent and "Example Domain" in sent[0][1]
        second = await runner.run_due(now=NOW + 121)
        assert len(second) == 1 and second[0].ok, second
        assert len(sent) == 2 and "Example Domain" in sent[1][1]
        directive = await md.get_directive(
            database, created.directive.directive_id)
        assert directive is not None and directive.state == md.STATE_ACTIVE
        assert int(directive.run_count or 0) >= 2
    finally:
        await browser_use.shutdown()
        await database.close()


@pytest.mark.asyncio
async def test_browser_process_reused_and_released_on_idle_and_shutdown(
        live_browser, monkeypatch):
    router = _router()
    ctx_a = _ctx(chat_id=CHAT, query="раз")
    ctx_b = _ctx(chat_id=OTHER_CHAT, query="два")
    out_a = json.loads(await router.dispatch(
        "browser", {"action": "open", "url": "https://example.com",
                    "wait_ms": 200}, ctx_a))
    out_b = json.loads(await router.dispatch(
        "browser", {"action": "open", "url": "https://httpbin.org/html"},
        ctx_b))
    assert out_a["status"] == "ok" and out_b["status"] == "ok"
    manager = browser_use._get_manager()
    browser = manager._browser
    assert browser is not None and manager._browser_connected()
    assert len(manager._sessions) == 2
    # More actions/messages in the same chat reuse the Chromium process and
    # that chat's context instead of launching Chromium per message.
    text_a = json.loads(await router.dispatch(
        "browser", {"action": "text"}, ctx_a))
    assert text_a["status"] == "ok"
    assert manager._browser is browser
    assert len(manager._sessions) == 2
    monkeypatch.setattr(browser_use, "SESSION_IDLE_SECONDS", 0.0)
    monkeypatch.setattr(browser_use, "BROWSER_IDLE_SECONDS", 0.0)
    await manager.cleanup_idle()
    assert manager._sessions == {}
    assert manager._browser is None
    await browser_use.shutdown()
    assert manager._browser is None and manager._sessions == {}


@pytest.mark.asyncio
async def test_browser_unavailable_reported_honestly_without_fallback(
        monkeypatch):
    monkeypatch.setattr(browser_use, "available", lambda: False)
    router = _router()
    ctx = _ctx()
    out = json.loads(await router.dispatch(
        "browser", {"action": "open", "url": "https://example.com"}, ctx))
    assert out["status"] == "error"
    assert out["reason"] in ("capability_disabled", "browser_unavailable")
    state = await caps.resolve("browser_use", CHAT, use_cache=False)
    assert state.status == caps.STATUS_DISABLED
    # There is no parallel/fallback browser implementation hidden behind it.
    assert "browser" not in {
        t["function"]["name"] for t in tool_schemas.active_tools()}
