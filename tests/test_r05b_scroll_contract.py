"""R05B-SCROLL static contract checks (spec ADMINBOT-R05B-FX-CORRECTIVE-SPEC §3).

Complements tests/js/r05b_scroll_test.js (runtime geometry/cache/mask flow) with
Python repository checks for the vendored bundle, mask scope, template marks,
privacy boundaries and build provenance. No browser/network needed.
"""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCENE = (ROOT / "web/static/neural/neural-scene.js").read_text()
VENDOR = (ROOT / "web/static/neural/neural-vendor.js").read_text()
CSS = (ROOT / "web/static/neural/neural.css").read_text()
INDEX = (ROOT / "web/index.html").read_text()
SCROLL_SRC = (ROOT / "web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts").read_text()
BUNDLE = (ROOT / "web/static/neural/vendor/canvas-ui.js").read_text()
PROV = (ROOT / "web/static/neural/vendor/canvas-ui/PROVENANCE.md").read_text()


def test_two_zone_geometry_and_settle_contracts():
    assert "function scrollZones(height)" in SCENE
    assert "function scrollStrength(y, z)" in SCENE
    assert "function touchesZone(rect, top, z)" in SCENE
    assert "return { h: h, band: band, pad: 52 };" in SCENE
    assert "return 0.5 + 0.5 * u * u * (3 - 2 * u);" in SCENE
    assert "Math.min(y, z.h - y) / z.band" in SCENE
    assert "Scene.prototype._scrollRowTarget" in SCENE
    assert "scrollStrength(docY - f.scrollTop, f.z)" in SCENE
    # Zone frame refreshed before dirty early-exit; old single-band adapter gone.
    upd = SCENE[SCENE.index("Scene.prototype._updateScrollSource"):SCENE.index("Scene.prototype._fxConfirmScrollFrame")]
    assert upd.index("this._fxFrame = { scrollTop: topNow") < upd.index(
        "if (!force && !this._scrollSourceDirty")
    assert "_scrollPoint" not in SCENE and "_scrollEffectRect" not in SCENE
    assert "_scrollBandRect" not in SCENE and "_scrollBandHeight" not in SCENE
    assert "setTimeout(function () {\n      self._scrollSettleTimer = 0;" in SCENE
    assert "}, 130);" in SCENE and "}, 500);" in SCENE
    assert "this._fxSettleDur = 220;" in SCENE
    assert "this._fxFinishScrollSettle();" in SCENE


def test_shader_density_floor_lag_and_bundle():
    assert "vec2 c2 = cell;" in SCROLL_SRC
    assert "float d2 = d;" in SCROLL_SRC and "float p2 = p;" in SCROLL_SRC
    assert "floor(vec2(px.x, px.y) / uDensity)" not in SCROLL_SRC
    assert "float solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, tShape));" in SCROLL_SRC
    assert "solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, t));" in SCROLL_SRC
    assert "1.0 - vSolid" in SCROLL_SRC
    assert "onFrameConfirmed?:" in SCROLL_SRC
    assert "rowWinProgress" in SCROLL_SRC and "densityChanged" in SCROLL_SRC
    assert "catchScale" in SCROLL_SRC and "explicitRowTarget" in SCROLL_SRC
    assert "lagLimit: 12" in SCENE and "lagLimit: 48" not in SCENE
    assert "coverAlpha: true" in SCENE
    # Built bundle is generated from src and carries the observable changes.
    assert "vec2 c2 = cell;" in BUNDLE
    assert "float solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, tShape));" in BUNDLE
    assert "rowWinProgress" in BUNDLE and "onFrameConfirmed" in BUNDLE
    assert "Built `web/static/neural/vendor/canvas-ui.js` SHA-256" in PROV
    assert "R05B-SCROLL adapter patch" in PROV


def test_source_index_fast_raster_and_confirmed_masks():
    for token in [
        "var FX_PRIVATE = [", "function indexTextParts(root, scroller, put)",
        "FX_SPATIAL_STEP = 128", "function chooseScrollRaster(scene, el, rect, exact)",
        "this._fxRuns = typeof WeakMap", "_fxEnsureFastRaster",
        "_fxRunLru", "FX_CACHE_PIXELS = 3600000", "_fxRecordFailure",
        "_fxFailureReady", "fxMeasureNodeLines", "range.getClientRects()",
        "scrollParts: true", "canvas.__ncCssYOffset = 0;",
        "Scene.prototype._fxConfirmScrollFrame",
        "pending.epoch !== (this.vendor.scrollEpoch || 0)",
        "this._scrollBlockGeneration(el) !== m.gen",
        "info.ok === false", "_fxClearSourceCanvas()",
    ]:
        assert token in SCENE, token
    # Masks are not applied inside source drawing; only in confirm callback.
    upd = SCENE[SCENE.index("Scene.prototype._updateScrollSource"):SCENE.index("Scene.prototype._fxConfirmScrollFrame")]
    assert "data-nc-scroll-mask" not in upd
    confirm = SCENE[SCENE.index("Scene.prototype._fxConfirmScrollFrame"):SCENE.index("Scene.prototype._scrollRowTarget")]
    assert "data-nc-scroll-mask" in confirm
    assert "ownership" not in SCENE[SCENE.index("Scene.prototype._updateScrollSource"):][:200].lower()
    # No live DOM innerHTML rewriting or secret serialization into diagnostics.
    sc_block = SCENE[SCENE.index("Scene.prototype._updateScrollSource"):SCENE.index("Scene.prototype._scheduleScrollStyleInvalidation")]
    assert "innerHTML" not in sc_block
    # Records carry geometry only (no text payload fields).
    assert "record.text" not in SCENE and "checkpointText" not in SCENE
    # Modal/selection/blur/visibility/context restoration hooks.
    assert "window.addEventListener('blur'" in SCENE
    assert "document.addEventListener('selectionchange'" in SCENE
    assert "webglcontextlost" in SCENE and "selfCtx._clearScrollMasks()" in SCENE
    assert "if (modalOpened)" in SCENE


def test_mask_scope_template_marks_and_vendor_scroll_parts():
    assert 'html[data-neural-ui] [data-fx-part="ink"][data-nc-scroll-mask="1"]' in CSS
    assert 'html[data-neural-ui] [data-fx-part="line"][data-nc-scroll-mask="1"]' in CSS
    assert "html[data-neural-ui] [data-nc-scroll-mask] {" not in CSS
    assert "button:not([data-nc-scroll-mask])" not in CSS
    assert "data-fx-part" in INDEX
    for section in [
        "module-toolbar", "module-card", "module-state", "nc-llm-row__model-text",
        "model-role-card__title", "model-task-row__label", "model-task-group__title",
        "nc-home-summary",
    ]:
        assert section in INDEX, section
    assert INDEX.count('data-fx-part="ink"') >= 40
    # FX_PRIVATE and vendor sensitive selector remain synchronized on shared holes.
    for sel in ["[data-secret]", ".shop-price", ".log-panel", "[data-fx-private]",
                ".nc-ascii", "canvas", "[role=\"dialog\"]"]:
        assert sel in SCENE and sel in VENDOR, sel
    assert "SCROLL_EXCLUDE, SCROLL_HOLE_SELECTOR" in SCENE
    assert "scrollParts" in VENDOR
    assert "function stripContentOnlyClone(clonedDoc, targetMarker, targetPath, scrollParts)" in VENDOR
    assert "if (!scrollParts) {" in VENDOR
    assert "if (contentOnly) stripContentOnlyClone(clonedDoc, targetMarker, targetPath, scrollParts)" in VENDOR
    assert "background-color: transparent !important" not in CSS
    # Decrypt keeps the border-stripped default content-only clone path.
    assert "border-color', 'transparent', 'important'" in VENDOR
