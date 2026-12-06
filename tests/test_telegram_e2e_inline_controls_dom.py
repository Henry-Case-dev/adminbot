"""Real-DOM contract tests for Telegram Web inline controls.

Telegram Web renders an inline URL button as an ``<a href>`` (WebK
``ReplyMarkupLayout.Button`` uses ``as: 'a'`` for ``inlineButtonTypeUrl``)
and a callback button as ``<button>``.  The old button-only selector counted
zero controls for a URL button, so the runner refused before clicking
(UI-EVIDENCE-01).  These tests exercise the real extraction selector and the
real click path against a local HTML fixture.

No Telegram account, network, navigation or credential is used: the fixture
records a click synchronously and never follows the link target.  The tests
skip when Playwright or its Chromium binary is unavailable.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

import pytest

pytest.importorskip("playwright.async_api")

from playwright.async_api import Page, async_playwright  # noqa: E402

from tools.telegram_e2e.browser import BrowserRunner  # noqa: E402
from tools.telegram_e2e.errors import BrowserUiError, ScenarioError  # noqa: E402
from tools.telegram_e2e.telegram_web import (  # noqa: E402
    MESSAGE_EXTRACTION_JS,
    TelegramWebPage,
)


@asynccontextmanager
async def _page(html: str) -> AsyncIterator[Page]:
    playwright = await async_playwright().start()
    browser = None
    try:
        try:
            browser = await playwright.chromium.launch()
        except Exception as exc:  # browser binary missing / host unsupported
            pytest.skip(f"Chromium is not available: {type(exc).__name__}")
        page = await browser.new_page()
        await page.set_content(html)
        yield page
    finally:
        if browser is not None:
            await browser.close()
        await playwright.stop()


def _message(message_id: int, body: str) -> str:
    return f'<div data-mid="{message_id}">{body}</div>'


def _anchor(
    label: str,
    *,
    classes: str = "reply-markup-button is-link",
    href: str = "https://mini.example/app?initData=SENTINEL-NOT-A-SECRET",
    icon: str = "",
    record: str = "this.textContent.trim()",
) -> str:
    return (
        f'<a class="{classes}" href="{href}" '
        'onclick="event.preventDefault();'
        'window.__clicks = (window.__clicks || []).concat(['
        f'{record}]);">'
        f'{icon}<span class="reply-markup-button-text">{label}</span></a>'
    )


def _icon_anchor(
    label: str,
    *,
    icon_class: str,
    glyph: str,
    aria_hidden: bool = True,
) -> str:
    """WebK-like URL button: decorative icon node + semantic label node."""
    hidden = ' aria-hidden="true"' if aria_hidden else ""
    icon = (
        f'<span class="{icon_class}"{hidden}>{glyph}</span>\n'
    )
    return _anchor(
        label,
        icon=icon,
        record=(
            "this.querySelector('.reply-markup-button-text')"
            "?.textContent.trim() || this.textContent.trim()"
        ),
    )


def _text_anchor(body: str) -> str:
    """URL button whose label is plain text nodes, without a label span."""
    return (
        '<a class="reply-markup-button" '
        'href="https://mini.example/app?initData=SENTINEL-NOT-A-SECRET" '
        'onclick="event.preventDefault();'
        'window.__clicks = (window.__clicks || []).concat(['
        'this.innerText.trim()]);">'
        f"{body}</a>"
    )


def _caption(text: str, *, attrs: str = "") -> str:
    return f'<span class="reply-markup-button-text" {attrs}>{text}</span>'


def _identified_control(
    identity: str,
    body: str,
    *,
    tag: str = "a",
    attrs: str = "",
) -> str:
    """Control whose click records a literal id, independent of label text."""
    href = ' href="#"' if tag == "a" else ""
    return (
        f'<{tag} class="reply-markup-button"{href} {attrs} '
        'onclick="event.preventDefault();'
        'window.__clicks = (window.__clicks || []).concat(['
        f"'{identity}']);\">"
        f"{body}</{tag}>"
    )


def _button(label: str, *, attrs: str = "") -> str:
    return (
        f'<button class="reply-markup-button" {attrs} '
        'onclick="window.__clicks = (window.__clicks || []).concat(['
        "this.textContent.trim()]);\">"
        f"{label}</button>"
    )


def _reply_markup(control: str) -> str:
    return f'<div class="reply-markup"><div class="reply-markup-row">{control}</div></div>'


def _text_link(label: str, href: str = "https://evil.example/x?initData=SENTINEL-NOT-A-SECRET") -> str:
    return f'<div class="text"><a href="{href}">{label}</a></div>'


ANCHOR_HTML = _message(
    744,
    _text_link("Открыть мини-приложение", "https://mini.example/not-a-button")
    + _reply_markup(_anchor("Открыть мини-приложение")),
)


@pytest.mark.asyncio
async def test_extraction_counts_inline_url_anchor_and_ignores_text_link():
    """The extraction gate must see the delivered URL button (RED before fix)."""
    html = _message(
        744,
        _reply_markup(_anchor("Открыть мини-приложение")),
    ) + _message(745, _text_link("Открыть мини-приложение"))
    async with _page(html) as page:
        raw = await page.evaluate(MESSAGE_EXTRACTION_JS)
        by_id = {item["id"]: item for item in raw}
        assert by_id[744]["buttons"] == 1
        assert by_id[745]["buttons"] == 0


@pytest.mark.asyncio
async def test_runner_clicks_inline_url_anchor_by_text_without_exposing_href():
    """The full runner path must click the anchor and keep its href private."""
    async with _page(ANCHOR_HTML) as page:
        adapter = TelegramWebPage(page, timeout_ms=2000)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(
            744, button_text="Открыть мини-приложение"
        )

        assert result == {
            "message_id": 744,
            "button_text": "Открыть мини-приложение",
            "clicked": True,
        }
        assert "SENTINEL-NOT-A-SECRET" not in repr(result)
        assert await page.evaluate("window.__clicks") == [
            "Открыть мини-приложение"
        ]


@pytest.mark.asyncio
async def test_existing_callback_button_still_clicks():
    """The pre-existing <button> contract is unchanged."""
    html = _message(744, _reply_markup(_button("OK")))
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=2000)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(744, button_text="OK")

        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["OK"]


@pytest.mark.asyncio
async def test_mixed_callback_and_url_controls_are_both_selectable():
    """A keyboard with both control tags must keep the text contract."""
    html = _message(
        744,
        _reply_markup(
            _button("OK") + _anchor("Открыть мини-приложение")
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=2000)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(
            744, button_text="Открыть мини-приложение"
        )

        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == [
            "Открыть мини-приложение"
        ]


@pytest.mark.asyncio
async def test_plain_text_link_is_not_an_inline_control():
    """A text link in the bubble must be refused, not navigated."""
    html = _message(745, _text_link("Открыть мини-приложение"))
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(ScenarioError, match="no enabled inline controls"):
            await runner.click_inline_button(
                745, button_text="Открыть мини-приложение"
            )
        assert await page.evaluate("window.__clicks") is None


@pytest.mark.asyncio
async def test_disabled_inline_control_is_not_counted_or_clicked():
    """Disabled controls (native and class-marked) are not success."""
    html = _message(
        744,
        _reply_markup(
            _button("OK", attrs="disabled")
            + _anchor(
                "Открыть мини-приложение",
                classes="reply-markup-button is-disabled",
            )
        ),
    )
    async with _page(html) as page:
        raw = await page.evaluate(MESSAGE_EXTRACTION_JS)
        assert raw[0]["buttons"] == 0

        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)
        with pytest.raises(ScenarioError, match="no enabled inline controls"):
            await runner.click_inline_button(
                744, button_text="Открыть мини-приложение"
            )
        assert await page.evaluate("window.__clicks") is None


@pytest.mark.asyncio
async def test_duplicate_inline_control_labels_are_refused():
    """Two matching controls are ambiguous; neither may be clicked."""
    html = _message(
        744,
        _reply_markup(
            _anchor("Открыть мини-приложение")
            + _anchor("Открыть мини-приложение")
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        with pytest.raises(BrowserUiError, match="more than one"):
            await adapter.click_inline_button_by_text(
                744, "Открыть мини-приложение"
            )
        assert await page.evaluate("window.__clicks") is None


@pytest.mark.asyncio
async def test_inline_search_finds_callback_after_twenty_anchors():
    """A complete scan reaches a callback behind 20 URL controls (R1)."""
    fillers = "".join(_anchor(f"Filler-{index}") for index in range(20))
    html = _message(744, _reply_markup(fillers + _button("Callback")))
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=2000)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(744, button_text="Callback")

        assert result == {
            "message_id": 744,
            "button_text": "Callback",
            "clicked": True,
        }
        assert await page.evaluate("window.__clicks") == ["Callback"]


@pytest.mark.asyncio
async def test_inline_duplicate_beyond_twenty_controls_is_refused():
    """A second matching label beyond the old prefix still refuses (R1)."""
    fillers = "".join(_anchor(f"Filler-{index}") for index in range(19))
    html = _message(
        744,
        _reply_markup(_button("Target") + fillers + _anchor("Target")),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        with pytest.raises(BrowserUiError, match="more than one"):
            await adapter.click_inline_button_by_text(744, "Target")
        assert await page.evaluate("window.__clicks") is None


@pytest.mark.asyncio
async def test_inline_label_ignores_decorative_icon_before_caption():
    """Live-like WebK URL button: icon glyph + LF must not hide the caption."""
    html = _message(
        744,
        _reply_markup(
            _icon_anchor(
                "Открыть мини-приложение",
                icon_class="tgico icon-mirror reply-markup-button-icon",
                glyph="&#xE918;",
                aria_hidden=False,
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=2000)
        runner = BrowserRunner(adapter)
        raw = await page.evaluate(MESSAGE_EXTRACTION_JS)
        assert raw[0]["buttons"] == 1

        result = await runner.click_inline_button(
            744, button_text="Открыть мини-приложение"
        )

        assert result == {
            "message_id": 744,
            "button_text": "Открыть мини-приложение",
            "clicked": True,
        }
        assert await page.evaluate("window.__clicks") == [
            "Открыть мини-приложение"
        ]


@pytest.mark.asyncio
async def test_inline_index_selects_decorative_icon_control():
    """The index path uses the same complete control set and message scope."""
    html = _message(
        744,
        _reply_markup(
            _icon_anchor(
                "Открыть мини-приложение",
                icon_class="tgico icon-mirror reply-markup-button-icon",
                glyph="&#xE918;",
                aria_hidden=False,
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=2000)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(744, button_index=0)

        assert result == {
            "message_id": 744,
            "button_index": 0,
            "clicked": True,
        }
        assert await page.evaluate("window.__clicks") == [
            "Открыть мини-приложение"
        ]


@pytest.mark.asyncio
async def test_inline_label_keeps_integral_emoji():
    """An intentional emoji in the caption is part of the exact label."""
    label = "🔥 Открыть мини-приложение"
    html = _message(744, _reply_markup(_anchor(label)))
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=2000)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(744, button_text=label)

        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == [label]
        with pytest.raises(BrowserUiError, match="no inline control"):
            await adapter.click_inline_button_by_text(
                744, "Открыть мини-приложение"
            )


@pytest.mark.asyncio
async def test_inline_label_reads_plain_text_nodes():
    """A label made of text nodes works without the semantic label span."""
    html = _message(
        744,
        _reply_markup(_text_anchor("Open <b>App</b>")),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=2000)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(744, button_text="Open App")

        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["Open App"]


@pytest.mark.asyncio
async def test_inline_duplicate_labels_with_different_icons_are_refused():
    """Different decorative icons do not make the same caption unambiguous."""
    html = _message(
        744,
        _reply_markup(
            _icon_anchor(
                "Target",
                icon_class="tgico icon-mirror reply-markup-button-icon",
                glyph="&#xE918;",
            )
            + _icon_anchor(
                "Target",
                icon_class="tgico icon-forward reply-markup-button-icon",
                glyph="&#xE919;",
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        with pytest.raises(BrowserUiError, match="more than one"):
            await adapter.click_inline_button_by_text(744, "Target")
        assert await page.evaluate("window.__clicks") is None


@pytest.mark.asyncio
async def test_callback_only_inline_control_still_clicks():
    """A callback-only button keeps the pre-existing plain-label contract."""
    html = _message(744, _reply_markup(_button("Callback")))
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=2000)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(744, button_text="Callback")

        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["Callback"]


@pytest.mark.asyncio
async def test_inline_label_hidden_caption_cannot_authorize_visible_other_action():
    """A hidden semantic caption must not select a different visible action."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "wrong-action",
                _caption("Open App", attrs='style="display:none"')
                + "<span>Cancel order</span>",
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []


@pytest.mark.asyncio
async def test_inline_label_uses_later_visible_semantic_node():
    """A hidden first semantic node must not hide a later visible caption."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "app",
                _caption("Stale label", attrs="hidden")
                + _caption("Open App"),
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(744, button_text="Open App")

        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["app"]


@pytest.mark.asyncio
async def test_inline_label_multiple_visible_fragments_are_one_caption():
    """Visible semantic fragments form the complete caption, not a prefix."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "wrong-action",
                _caption("Open") + " " + _caption("App"),
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open")
        assert await page.evaluate("window.__clicks || []") == []

        await page.evaluate("window.__clicks=[]")
        result = await runner.click_inline_button(744, button_text="Open App")
        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["wrong-action"]


@pytest.mark.asyncio
async def test_inline_label_duplicate_beyond_twenty_with_hidden_first_node_refuses():
    """A hidden first label must not hide a duplicate at position 21."""
    controls = (
        _identified_control("first", _caption("Open App"))
        + "".join(
            _identified_control(f"filler{index}", _caption(f"Filler {index}"))
            for index in range(19)
        )
        + _identified_control(
            "second",
            _caption("Stale label", attrs="hidden")
            + _caption("Open App"),
        )
    )
    html = _message(744, _reply_markup(controls))
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="more than one"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []


@pytest.mark.asyncio
async def test_inline_label_opacity_zero_only_does_not_click():
    """An opacity-0-only caption is not a visible label."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "ghost",
                _caption("Open App", attrs='style="opacity:0"'),
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []


@pytest.mark.asyncio
async def test_inline_label_offscreen_only_does_not_click():
    """An off-control-only caption is not a visible label."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "ghost",
                _caption(
                    "Open App",
                    attrs='style="position:absolute;left:-10000px"',
                ),
                attrs='style="display:inline-block;width:60px;height:20px"',
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []


@pytest.mark.asyncio
async def test_inline_label_zero_size_only_does_not_resurrect_hidden_text():
    """A zero-size semantic caption must not fall back to hidden text."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "ghost",
                _caption(
                    "Open App",
                    attrs=(
                        'style="display:inline-block;width:0;height:0;'
                        'overflow:hidden"'
                    ),
                ),
                attrs='style="display:inline-block;width:60px;height:20px"',
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []


@pytest.mark.asyncio
async def test_inline_label_aria_hidden_only_does_not_resurrect_hidden_text():
    """An aria-hidden-only semantic caption must not fall back to its text."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "ghost",
                _caption("Open App", attrs='aria-hidden="true"'),
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []


@pytest.mark.asyncio
async def test_inline_label_opacity_zero_caption_cannot_authorize_other_action():
    """An opacity-0 caption must not select a different visible action."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "wrong-action",
                _caption("Open App", attrs='style="opacity:0"')
                + "<span>Cancel order</span>",
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []

        result = await runner.click_inline_button(
            744, button_text="Cancel order"
        )
        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["wrong-action"]


@pytest.mark.asyncio
async def test_inline_label_offscreen_caption_cannot_authorize_other_action():
    """An off-control caption must not select a different visible action."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "wrong-action",
                _caption(
                    "Open App",
                    attrs='style="position:absolute;left:-10000px"',
                )
                + "<span>Cancel order</span>",
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []

        result = await runner.click_inline_button(
            744, button_text="Cancel order"
        )
        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["wrong-action"]


@pytest.mark.asyncio
async def test_inline_label_ignores_opacity_zero_stale_fragment():
    """A hidden stale fragment must not poison the visible caption."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "app",
                _caption("Stale label", attrs='style="opacity:0"')
                + _caption("Open App"),
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(744, button_text="Open App")
        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["app"]


@pytest.mark.asyncio
async def test_inline_label_opacity_zero_duplicate_does_not_create_ambiguity():
    """An opacity-0 duplicate control must not create false ambiguity."""
    html = _message(
        744,
        _reply_markup(
            _identified_control("visible", _caption("Open App"))
            + _identified_control(
                "ghost",
                _caption("Open App", attrs='style="opacity:0"'),
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(744, button_text="Open App")
        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["visible"]


@pytest.mark.asyncio
async def test_inline_label_mixed_text_fragment_builds_complete_caption():
    """Visible text-node fragments belong to the complete caption."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "wrong-action",
                _caption("Open") + " App",
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open")
        assert await page.evaluate("window.__clicks || []") == []

        result = await runner.click_inline_button(744, button_text="Open App")
        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["wrong-action"]


@pytest.mark.asyncio
async def test_inline_label_no_whitespace_fragments_keep_no_space():
    """Adjacent fragments with no whitespace render as one word."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "wrong-action",
                _caption("Open") + _caption("App"),
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []

        result = await runner.click_inline_button(744, button_text="OpenApp")
        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["wrong-action"]


@pytest.mark.asyncio
async def test_inline_clipped_duplicate_is_not_ambiguous():
    """A clipped ancestor must remove its control from the painted set."""
    clipped = (
        '<div class="reply-markup-row" style="overflow:hidden;height:0">'
        + _identified_control("clipped", _caption("Open App"))
        + "</div>"
    )
    visible = (
        '<div class="reply-markup-row">'
        + _identified_control("visible", _caption("Open App"))
        + "</div>"
    )
    html = _message(
        744,
        '<div class="reply-markup">' + clipped + visible + "</div>",
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(744, button_text="Open App")

        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["visible"]


@pytest.mark.timeout(10)
@pytest.mark.asyncio
async def test_inline_clipped_only_refuses_cleanly():
    """A clipped-only control is a clean refusal, not a click timeout."""
    clipped = (
        '<div class="reply-markup-row" style="overflow:hidden;height:0">'
        + _identified_control("clipped", _caption("Open App"))
        + "</div>"
    )
    html = _message(744, '<div class="reply-markup">' + clipped + "</div>")
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(ScenarioError, match="no enabled inline controls"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []


@pytest.mark.asyncio
async def test_inline_flex_adjacent_whitespace_has_no_space():
    """Flex layout removes inter-item whitespace from the painted caption."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "wrong-action",
                _caption("Open") + " " + _caption("App"),
                attrs='style="display:flex"',
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []

        result = await runner.click_inline_button(744, button_text="OpenApp")
        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["wrong-action"]


@pytest.mark.asyncio
async def test_inline_zero_size_whitespace_has_no_space():
    """A zero-size whitespace span contributes no painted space."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "wrong-action",
                _caption("Open")
                + '<span style="display:inline-block;width:0;height:0;'
                  'overflow:hidden"> </span>'
                + _caption("App"),
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        with pytest.raises(BrowserUiError, match="no inline control"):
            await runner.click_inline_button(744, button_text="Open App")
        assert await page.evaluate("window.__clicks || []") == []

        result = await runner.click_inline_button(744, button_text="OpenApp")
        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["wrong-action"]


@pytest.mark.asyncio
async def test_inline_visibility_override_keeps_visible_text():
    """A visible descendant overrides a hidden ancestor's visibility."""
    html = _message(
        744,
        _reply_markup(
            _identified_control(
                "app",
                '<span style="visibility:hidden">'
                '<span style="visibility:visible">Visible Text</span>'
                "</span>",
            )
        ),
    )
    async with _page(html) as page:
        adapter = TelegramWebPage(page, timeout_ms=500)
        runner = BrowserRunner(adapter)

        result = await runner.click_inline_button(
            744, button_text="Visible Text"
        )
        assert result["clicked"] is True
        assert await page.evaluate("window.__clicks") == ["app"]
