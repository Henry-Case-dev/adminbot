"""R05B-SCROLL static contract checks (R05B spec + SCROLL addendum §2).

Complements tests/js/r05b_scroll_test.js (runtime geometry/cache/mask flow) with
Python repository checks for the vendored bundle, prepared-frame/surface
contract, layer ownership/rendering, split masks, privacy boundaries and build
provenance. No browser/network needed.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENE = (ROOT / "web/static/neural/neural-scene.js").read_text()
VENDOR = (ROOT / "web/static/neural/neural-vendor.js").read_text()
CSS = (ROOT / "web/static/neural/neural.css").read_text()
INDEX = (ROOT / "web/index.html").read_text()
SCROLL_SRC = (ROOT / "web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts").read_text()
BUNDLE = (ROOT / "web/static/neural/vendor/canvas-ui.js").read_text()
PROV = (ROOT / "web/static/neural/vendor/canvas-ui/PROVENANCE.md").read_text()


def _between(text: str, start: str, end: str) -> str:
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_two_zone_geometry_and_settle_contracts():
    assert "function scrollZones(height)" in SCENE
    assert "function scrollStrength(y, z)" in SCENE
    assert "function touchesZone(rect, top, z)" in SCENE
    assert "return { h: h, band: band, pad: 52 };" in SCENE
    assert "return 0.5 + 0.5 * u * u * (3 - 2 * u);" in SCENE
    assert "Math.min(y, z.h - y) / z.band" in SCENE
    assert "Scene.prototype._scrollRowTarget" in SCENE
    assert "scrollStrength(docY - f.scrollTop, f.z)" in SCENE
    upd = _between(SCENE, "Scene.prototype._updateScrollSource = function",
                   "Scene.prototype._fxConfirmScrollFrame = function")
    assert upd.index("this._fxFrame = { scrollTop: topNow") < upd.index(
        "if (!force && existing && existing.valid")
    assert "sameScrollFrame(existing, this)" in upd
    assert "_scrollPoint" not in SCENE and "_scrollEffectRect" not in SCENE
    assert "_scrollBandRect" not in SCENE and "_scrollBandHeight" not in SCENE
    assert "self._scrollSettleTimer = 0;" in SCENE
    assert "}, 130);" in SCENE and "}, 500);" in SCENE
    assert "this._fxSettleDur = 220;" in SCENE
    assert "this._fxFinishScrollSettle();" in SCENE


def test_shader_prepared_frame_density_floor_lag_and_bundle():
    assert "export interface ParticleScrollPreparedFrame" in SCROLL_SRC
    assert "beforeFrame?: () => ParticleScrollPreparedFrame | null;" in SCROLL_SRC
    assert "prepared: ParticleScrollPreparedFrame" in SCROLL_SRC
    assert "const docTop = Number(prepared.surfaceDocTop) || 0;" in SCROLL_SRC
    assert "gl.uniform1f(base.uniforms.uScroll, docTop);" in SCROLL_SRC
    assert "gl.uniform1f(points.uniforms.uScroll, docTop);" in SCROLL_SRC
    assert "confirmFrame(prepared.id ?? null, true, rowsAssembled)" in SCROLL_SRC
    assert "confirmFrame(null, false, false, \"no-frame\")" in SCROLL_SRC
    assert "intersection.observe(content);" in SCROLL_SRC
    assert "\"upload\"" in SCROLL_SRC and "\"context\"" in SCROLL_SRC
    assert "vec2 c2 = cell;" in SCROLL_SRC
    assert "float d2 = d;" in SCROLL_SRC and "float p2 = p;" in SCROLL_SRC
    assert "floor(vec2(px.x, px.y) / uDensity)" not in SCROLL_SRC
    assert "float solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, tShape));" in SCROLL_SRC
    assert "solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, t));" in SCROLL_SRC
    assert "1.0 - vSolid" in SCROLL_SRC
    assert "onFrameConfirmed?:" in SCROLL_SRC
    assert "rowWinProgress" in SCROLL_SRC and "densityChanged" in SCROLL_SRC
    assert "catchScale" in SCROLL_SRC and "explicitRowTarget" in SCROLL_SRC
    # uLag only affects the scattered particle pass, never the readable base layer.
    base_frag = _between(SCROLL_SRC, "const BASE_FRAG =", "const POINT_VERT =")
    point_vert = _between(SCROLL_SRC, "const POINT_VERT =", "const POINT_FRAG =")
    assert "uLag" not in base_frag
    assert "pos.y += uLag * (1.0 - e)" in point_vert
    assert "lagLimit: 12" in SCENE and "lagLimit: 48" not in SCENE
    assert "coverAlpha: true" in SCENE
    assert "vec2 c2 = cell;" in BUNDLE
    assert "float solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, tShape));" in BUNDLE
    assert "rowWinProgress" in BUNDLE and "onFrameConfirmed" in BUNDLE
    assert "surfaceDocTop" in BUNDLE and "no-frame" in BUNDLE
    assert "Built `web/static/neural/vendor/canvas-ui.js` SHA-256" in PROV
    assert "R05B-SCROLL adapter patch" in PROV


def test_source_index_rendering_and_prepared_surface():
    for token in [
        "var FX_PRIVATE = [", "var FX_SURFACE_SELECTOR = [",
        "var FX_FILL_SELECTOR = [", "var FX_SAFE_CANVAS_SELECTOR = [",
        "function indexTextParts(root, scroller, put)",
        "FX_SPATIAL_STEP = 128", "function chooseScrollRaster(scene, el, rect, exact, role)",
        "function sameScrollFrame(prepared, scene)",
        "prepared.layoutRevision === scene.layoutRevision",
        "Scene.prototype._fxKeyEntry", "key: 'fx:' + nid + ':' + role",
        "this._fxRuns = typeof WeakMap", "Scene.prototype._fxEnsureFastRaster",
        "Scene.prototype._fxRunStore", "_fxRunLru", "FX_CACHE_PIXELS = 3600000",
        "Scene.prototype._fxRecordFailure", "Scene.prototype._fxFailureReady",
        "fxMeasureNodeLines", "range.getClientRects()",
        "fxDrawTextParts", "fxDrawAsciiElement", "fxDrawElementLines",
        "fxDrawElementFill", "fxDrawSvgShape", "fxDrawSafeCanvas",
        "fxDrawRadialGradient", "fxRasterCoverage", "fxLayerHasVisibleCoverage",
        "function fxAttrsUnmaskedNodes", "FX_ALL_MASK_ATTRS",
        "Scene.prototype._captureScrollBlockSnapshot",
        "scrollParts: true,", "fxLayer: role", "fxTextAll: !!record.textAll",
        "Scene.prototype._fxSetLayerMask", "Scene.prototype._fxApplyMaskDiff",
        "Scene.prototype._fxHoldMaskIdle",
        "Scene.prototype._fxConfirmScrollFrame",
        "pending.epoch !== (this.vendor.scrollEpoch || 0)",
        "sameScrollFrame(pending, this)",
        "this._scrollBlockGeneration(el) !== m.gen",
        "info.ok === false", "frameId == null", "_fxClearSourceCanvas()",
        "this._fxPreparedFrame = null",
        "out.style.top = surfDocTop + 'px';",
        "surfClientLeft", "surfClientTop", "layoutRevision: this.layoutRevision",
    ]:
        assert token in SCENE, token
    upd = _between(SCENE, "Scene.prototype._updateScrollSource = function",
                   "Scene.prototype._fxConfirmScrollFrame = function")
    assert "data-nc-scroll-mask" not in upd
    # one node can own several roles; layer masks applied only after confirmation
    assert "role === 'fill' ? 0 : role === 'line' ? 1 : role === 'graphic' ? 2 : 3" in SCENE
    assert "el.closest && el.closest('svg')" in SCENE
    assert "svgShape: true" in SCENE and "noHeavy: true" in SCENE
    confirm = _between(SCENE, "Scene.prototype._fxConfirmScrollFrame = function",
                       "Scene.prototype._scrollRowTarget = function")
    assert "_fxApplyMaskDiff(next)" in confirm
    assert "sameScrollFrame(pending, this)" in confirm
    # no whole-document cloning / innerHTML in scroll frames; no text payload in records
    sc_block = _between(SCENE, "Scene.prototype._updateScrollSource = function",
                        "Scene.prototype._scheduleScrollStyleInvalidation = function")
    assert "innerHTML" not in sc_block
    assert "html2canvas(" not in sc_block and "snapshot(" not in sc_block
    import re
    assert not re.search(r"\brecord\.text\b", SCENE) and "checkpointText" not in SCENE
    # layoutRevision bumps on geometry/font/route/data/invalidation triggers
    assert "Scene.prototype._bumpLayoutRevision" in SCENE
    assert SCENE.count("_bumpLayoutRevision()") >= 4
    assert "document.fonts.addEventListener('loadingdone'" in SCENE
    assert "new ResizeObserver" in SCENE
    assert "visualViewport.addEventListener('resize'" in SCENE
    assert "window.addEventListener('orientationchange'" in SCENE
    # Modal/selection/blur/visibility/context restoration hooks.
    assert "window.addEventListener('blur'" in SCENE
    assert "document.addEventListener('selectionchange'" in SCENE
    assert "webglcontextlost" in SCENE and "selfCtx._clearScrollMasks()" in SCENE
    assert "if (modalOpened)" in SCENE
    assert "attributeFilter: ['class', 'style', 'hidden', 'disabled', 'open', 'inert']" in SCENE


def test_split_mask_scope_template_marks_and_vendor_layers():
    for token in [
        '[data-nc-scroll-mask-text="1"]', '[data-nc-scroll-mask-text="all"]',
        '[data-nc-scroll-mask-line="1"]', '[data-nc-scroll-mask-fill="1"]',
        '[data-nc-scroll-mask-graphic="1"]', '[data-nc-scroll-mask-idle]',
        'svg [data-nc-scroll-mask-fill="1"]', 'svg [data-nc-scroll-mask-line="1"]',
        'transition: none !important;',
    ]:
        assert token in CSS, token
    assert "html[data-neural-ui] [data-nc-scroll-mask] {" not in CSS
    assert "button:not([data-nc-scroll-mask])" not in CSS
    assert "data-fx-part" in INDEX
    assert INDEX.count('data-fx-part="ink"') >= 40
    assert 'data-fx-safe-canvas' in INDEX and 'data-viz-cell' in INDEX
    assert INDEX.count('data-fx-part="fill"') >= 6
    # vendor per-layer clone + mask removal in clone; Scroll option keeps Decrypt default
    for token in [
        "function stripContentOnlyClone(clonedDoc, targetMarker, targetPath, scrollParts, fxLayer, fxTextAll)",
        "isScrollLayer = !!(scrollParts && fxLayer)",
        "fxLayer === 'fill'", "fxLayer === 'line'", "fxTextAll",
        "fxLayer === 'text' && !fxTextAll",
        "if (!scrollParts) {", "border-color', 'transparent', 'important'",
        "data-nc-scroll-mask-graphic", "holdSnapshotMetricStyle",
    ]:
        assert token in VENDOR, token
    assert "if (contentOnly) stripContentOnlyClone(clonedDoc, targetMarker, targetPath, scrollParts, fxLayer, fxTextAll)" in VENDOR
    # Safe traversal: sensitive/private holes stay native; ASCII and allowlisted
    # canvases are no longer blanket-excluded; arbitrary canvas stays ignored.
    for sel in ["[data-secret]", ".shop-price", ".log-panel", "[data-fx-private]",
                "input", "textarea", "select", "[role=\"dialog\"]"]:
        assert sel in SCENE and sel in VENDOR, sel
    assert ".nc-ascii" not in VENDOR
    assert "SCROLL_EXCLUDE, SCROLL_HOLE_SELECTOR" in SCENE
    assert "'canvas'" not in _between(SCENE, "var SCROLL_HOLE_SELECTOR = [", "var SCROLL_BLOCK_SELECTOR")
    assert "FX_SAFE_CANVAS_SELECTOR" in SCENE
    assert "canvas[data-fx-safe-canvas]" in SCENE
    assert ".cognition-graph canvas:not(.cog-fx)" in SCENE
    assert "canvas" in VENDOR  # vendor clone still hides all canvases in snapshots
