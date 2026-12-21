"""R05B-LAYOUT — corrective spec §6 constants and executable JS contract.

Covers unified Modules width/5-card grid, Status summary/links/brain/table
layout, heartbeat tooltip placement/portal/scroll exclusion, module telemetry
copy separation and section-transition review items. The JS test exercises
the real app.js/neural-scene.js code paths in Node; these Python checks pin
the rendered source contracts and run that test.
"""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
SCENE = (ROOT / "web" / "static" / "neural" / "neural-scene.js").read_text(encoding="utf-8")
VENDOR = (ROOT / "web" / "static" / "neural" / "neural-vendor.js").read_text(encoding="utf-8")
CSS_NEURAL = (ROOT / "web" / "static" / "neural" / "neural.css").read_text(encoding="utf-8")
CSS_APP = (ROOT / "web" / "static" / "app.css").read_text(encoding="utf-8")


def test_js_layout_contract():
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("node недоступен — JS-unit пропущен")
    script = ROOT / "tests" / "js" / "r05b_layout_test.js"
    assert script.exists()
    res = subprocess.run(
        [node, str(script)], capture_output=True, text=True, timeout=120,
        cwd=str(ROOT))
    assert res.returncode == 0, (
        "R05B-LAYOUT JS contract failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
        % (res.stdout, res.stderr))
    assert "R05B-LAYOUT-OK" in res.stdout


def test_modules_unified_width_and_five_card_grid():
    assert 'class="module-list" role="list" :data-count="g.items.length"' in INDEX
    assert "html[data-neural-ui] .module-toolbar,\nhtml[data-neural-ui] .module-catalog,\nhtml[data-neural-ui] .nc-page-frame > .nc-frame__content > .module-toolbar,\nhtml[data-neural-ui] .nc-page-frame > .nc-frame__content > .module-catalog {\n  width: 100%;\n  max-width: 1440px;" in CSS_NEURAL
    assert "html[data-neural-ui] .module-group { container-type: inline-size; }" in CSS_NEURAL
    assert '@container (min-width: 1242px) and (max-width: 1555px)' in CSS_NEURAL
    assert 'html[data-neural-ui] .module-catalog .module-list[data-count="5"]' in CSS_NEURAL
    assert "grid-template-columns: repeat(3, minmax(0, 1fr)) !important;" in CSS_NEURAL
    assert "repeat(auto-fit, minmax(min(100%, 300px), 1fr)) !important" in CSS_NEURAL
    assert "max-width: 420px" not in CSS_NEURAL[CSS_NEURAL.index(
        "html[data-neural-ui] .module-card {"):CSS_NEURAL.index(
        "html[data-neural-ui] .module-card {") + 160]
    wide = CSS_APP[CSS_APP.index("@media (min-width: 1440px) {"):
                   CSS_APP.index("/* ── 7. Модалки")]
    assert "max-width: 78rem" in wide and ".module-list" in wide
    assert ".module-catalog .module-list,\n  .app-shell.ia-v2 .module-quick-wrap,\n  .app-shell.ia-v2 .module-toolbar { max-width: 1440px; }" in wide


def test_status_layout_and_mobile_order():
    assert '"summary brain"\n    "links brain"\n    "models models"' in CSS_NEURAL
    assert "grid-template-rows: auto 1fr auto;" in CSS_NEURAL
    assert "@media (min-width: 861px)" in CSS_NEURAL
    assert "align-self: stretch;" in CSS_NEURAL
    assert "flex: 1 1 auto;" in CSS_NEURAL
    assert ".nc-home-summary { grid-area: summary; align-self: start; }" in CSS_NEURAL
    assert 'grid-template-areas: "summary" "links" "brain" "models";\n    grid-template-rows: none;' in CSS_NEURAL
    hero = INDEX[INDEX.index('class="nc-home-hero'):INDEX.index('status-grid')]
    assert hero.index("nc-home-summary") < hero.index("nc-home-brain-frame") < \
        hero.index('class="nc-quick-links"') < hero.index("data-status-models")


def test_heartbeat_tooltip_placement_portal_and_scroll_exclusion():
    hb = INDEX[INDEX.index('data-status-seg="heartbeat"'):INDEX.index('data-status-seg="server"')]
    assert '<teleport to="body" :disabled="!hbTipPortal">' in hb
    assert 'id="hb-tip"' in hb and 'class="hb-tip"' in hb
    assert 'aria-describedby="hb-tip"' in hb
    assert "hb-tip--above" in hb and "hb-tip--portal" in hb
    assert "heartbeatTip.cpu" in hb and "heartbeatTip.updated" in hb
    assert ".hb-tip--above { top: auto; bottom: calc(100% + 4px); }" in CSS_APP
    assert ".hb-tip--portal {" in CSS_APP and "position: fixed;" in CSS_APP
    assert "max-width: min(320px, calc(100vw - 16px));" in CSS_APP
    assert "html[data-neural-ui] .hb-tip--portal { z-index: 55; }" in CSS_NEURAL
    assert "hbTipPortal: false" in APP and "hbTipPlacement: 'bottom'" in APP
    assert "_positionHeartbeatTip: function ()" in APP
    assert "hbTipPlacement = placeAbove ? 'above' : 'bottom';" in APP
    assert "this.hbTipPortal = portal;" in APP
    for attr in ("pointerdown", "touchstart", "keydown"):
        assert attr in APP[APP.index("_armHeartbeatTipOutside: function"):APP.index("_disarmHeartbeatTipOutside: function")]
    assert "closest('#hb-tip')" in APP
    scroll_exclude = SCENE[SCENE.index("var SCROLL_EXCLUDE = ["):
                           SCENE.index("var REVEAL_EXCLUDE = [")]
    reveal_exclude = SCENE[SCENE.index("var REVEAL_EXCLUDE = ["):
                           SCENE.index("var SCROLL_HOLE_SELECTOR = [")]
    scroll_holes = SCENE[SCENE.index("var SCROLL_HOLE_SELECTOR = ["):
                         SCENE.index("function isInputCardEl")]
    for block in (scroll_exclude, reveal_exclude, scroll_holes):
        assert ".hb-tip" in block
    sensitive = VENDOR[VENDOR.index("var SENSITIVE_SELECTOR = ["):
                       VENDOR.index("function isIgnoredNode")]
    assert ".hb-tip" in sensitive


def test_module_telemetry_copy_and_separation():
    work = APP[APP.index("moduleCardWork: function (m) {"):
               APP.index("moduleGroupCheckedShort: function (g) {")]
    assert "text: 'Нет данных о работе'" in work
    assert "text: 'Проверяем'" in work
    assert "text: 'Не удалось проверить'" in work
    assert "text: 'Работает'" in work and "text: 'Пока нет запусков'" in work
    assert "text: 'Измерение не подтверждено'" not in work
    assert "text: 'Нет данных о запусках'" not in work
    assert "last_activity_at" in work and "Последняя активность:" in work
    assert "st.ready === true && st.effective_runtime !== false" in work
    assert "st.observed === 'pending'" in work and "st.checking === true" in work
    assert ":title=\"moduleCardWork(m).title || null\"" in INDEX
    assert ":aria-label=\"moduleCardWork(m).title ? (moduleCardWork(m).text + ': ' + moduleCardWork(m).title) : null\"" in INDEX
    assert "moduleCardEnabled: function (m)" in APP


def test_section_transition_targets_composition_and_pending():
    collect = SCENE[SCENE.index("Scene.prototype._collectRevealSectionTargets = function"):
                    SCENE.index("Scene.prototype._revealComposition = function")]
    assert "el.matches('.nc-home-hero')" in collect and "return false;" in collect
    comp = SCENE[SCENE.index("Scene.prototype._revealComposition = function"):
                 SCENE.index("Scene.prototype._revealSection = function")]
    assert "targets: targets.slice()" in comp
    assert "startedAt: null" in comp
    assert "_group: group" in comp
    assert "this._revealOne(target, merged);" in comp
    assert "var computeUnion = function" in comp
    assert "bounds: proxy" in comp
    fallback = SCENE[SCENE.index("Scene.prototype._drawRevealFallbackSource = function"):
                     SCENE.index("Scene.prototype._flushPendingReveals = function")]
    assert "ctx.clearRect(0, 0, sw, sh);" in fallback
    assert "ctx.fillStyle = '#08090b';" in fallback
    one = SCENE[SCENE.index("Scene.prototype._revealOne = function"):
                SCENE.index("Scene.prototype.selectBurst = function")]
    assert "items[i].target.isConnected === false" in one
    assert "group.startedAt == null" in one and "startedAt = group.startedAt;" in one
    watcher = SCENE[SCENE.index("Scene.prototype._revealSection = function"):
                    SCENE.index("Scene.prototype.reveal = function")]
    assert "self.vendor.revealPending || []" in watcher
    on_scroll = SCENE[SCENE.index("Scene.prototype._onScroll = function"):
                      SCENE.index("Scene.prototype._routeEpoch")]
    assert "staleReveals.length || hasRevealPending" in on_scroll
    assert ".cancelled = true;" in on_scroll
    assert "_programmaticScrollResetMatches()" in on_scroll
