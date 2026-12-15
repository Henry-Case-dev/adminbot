"""SHOP-UI-REBUILD-01 M1/M3: compact nav and mobile scope chip contract.

Rendered behavior at 320/390 is proven by the candidate-bound Playwright
evidence (``evidence/shop-ui-rebuild-fix-255a``); these checks pin the small
CSS/HTML facts that make that rendering stable, so a later edit cannot bring
back letter-broken tab labels or a clipped area chip without a red test.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "web" / "static" / "app.css").read_text(encoding="utf-8")
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")


def _rule(css: str, selector: str) -> str:
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert match is not None, f"missing CSS rule: {selector}"
    return match.group(1)


def test_compact_tab_labels_never_break_by_letters():
    tabs = _rule(CSS, ".shop-compact .shop-tabs")
    tab = _rule(CSS, ".shop-compact .shop-tab")
    count = _rule(CSS, ".shop-compact .shop-tab__count")
    assert "flex-wrap:nowrap" in tabs
    assert "flex:1 1 auto" in tab
    assert "white-space:nowrap" in tab
    # `.shop-compact` sets overflow-wrap:anywhere for prose; the nav must
    # reset it or the label becomes breakable at any character.
    assert "overflow-wrap:normal" in tab
    assert "word-break:normal" in tab
    assert "flex:0 0 auto" in count


def test_mobile_behavior_scope_head_stacks_and_chip_may_wrap():
    # The «Поведение меню» head is not inside `.shop-timers`; on phones it
    # must use the same stacked composition, otherwise the chip leaves 320.
    blocks = [m.group(1) for m in re.finditer(
        r"@media\s*\(max-width:\s*767px\)\s*\{(.*?)\n\}", CSS, re.DOTALL)]
    assert blocks, "missing 767px mobile CSS block"
    block = next((b for b in blocks if ".shop-menu-behavior" in b), "")
    assert block, "no 767px block scopes the behavior section"
    assert re.search(
        r"\.shop-menu-behavior\s+\.shop-section-head\s*\{[^}]*"
        r"flex-direction:column", block)
    scope = _rule(CSS, ".shop-timer-scope")
    assert "max-width:100%" in scope
    badge = _rule(CSS, ".shop-timer-scope .badge")
    assert "max-width:100%" in badge
    assert "overflow-wrap:anywhere" in badge


def test_admin_test_control_runs_every_implemented_product():
    # M2: the «Тестировать» button must not be disabled just because the
    # product uses the semantic intake; the same checkout is the admin run.
    match = re.search(
        r"<button[^>]*data-shop-admin-test[^>]*>", INDEX, re.DOTALL)
    assert match is not None, "missing admin test button"
    button = match.group(0)
    assert "shopUsesIntake" not in button
    assert "p.admin_run_available === false" in button
    assert "!shopCanAdminRun(p)" in button
    assert "shopAdminTestBlockedReason(p)" in button
    # A chat-scoped product cannot run from the global scope; the control is
    # disabled and names the missing chat instead of silently doing nothing.
    assert "p.scope === 'chat' && activeChatId == null" in button
    assert "Тест проходит в чате" not in INDEX
    assert "data-shop-admin-need-chat" in INDEX
    # A disabled/unavailable product must not leave an active dead control:
    # the row renders an explicit human reason (also as tooltip), while the
    # enabled product test path stays the same checkout.
    assert "data-shop-admin-test-reason" in INDEX
    assert "shopAdminTestBlockedReason(p)" in INDEX
