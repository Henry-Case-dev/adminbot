/* Neural Console — thin adapters around the original vendored engines
 * (Canvas UI Vanilla WebGL components and ascii.rest pieces) and a bounded
 * raster-capture fallback when native HTML-in-Canvas is unavailable.
 * No design effect algorithm is reimplemented here.
 */
(function (root) {
  'use strict';

  // Capabilities are independent: ParticleSelect only needs CanvasUI, local
  // raster captures additionally need html2canvas. Never require html2canvas
  // for unrelated engines.
  function hasCanvasUI() {
    return !!(root.CanvasUI && typeof root.CanvasUI.createVHS === 'function');
  }
  function hasCapture() {
    return !!(root.html2canvas && typeof root.html2canvas === 'function');
  }
  function ready() {
    return hasCanvasUI();
  }

  var graphicsLoading = null;
  function loadScript(src, id) {
    return new Promise(function (resolve, reject) {
      var existing = id ? document.getElementById(id) : null;
      if (existing) {
        if (existing.getAttribute('data-loaded') === '1') { resolve(); return; }
        existing.addEventListener('load', function () { resolve(); }, { once: true });
        existing.addEventListener('error', function () { reject(new Error('script error')); }, { once: true });
        return;
      }
      var s = document.createElement('script');
      s.src = src;
      s.async = true;
      if (id) s.id = id;
      s.onload = function () {
        s.setAttribute('data-loaded', '1');
        resolve();
      };
      s.onerror = function () { reject(new Error('script load failed: ' + src)); };
      document.head.appendChild(s);
    });
  }

  // Heavy graphics modules are requested after the usable shell is on screen.
  // Each module announces readiness independently so a slow/failed module
  // never blocks forms, navigation or the other effect.
  function loadGraphics() {
    if (graphicsLoading) return graphicsLoading;
    var v = root.__APP_VERSION__ || '';
    var qs = v ? ('?v=' + encodeURIComponent(v)) : '';
    var announce = function (name) {
      try {
        root.dispatchEvent(new CustomEvent('neural-modules-ready', { detail: { module: name } }));
      } catch (e) {}
    };
    var pCanvas = hasCanvasUI()
      ? Promise.resolve()
      : loadScript('/static/neural/vendor/canvas-ui.js' + qs, 'nc-canvas-ui')
          .catch(function () {});
    var pHtml2 = hasCapture()
      ? Promise.resolve()
      : loadScript('/static/neural/vendor/html2canvas.min.js' + qs, 'nc-html2canvas')
          .catch(function () {});
    graphicsLoading = Promise.all([
      pCanvas.then(function () { announce('canvas-ui'); }),
      pHtml2.then(function () { announce('html2canvas'); })
    ]);
    return graphicsLoading;
  }

  var SENSITIVE_SELECTOR = [
    // Synchronized with neural-scene.js SCROLL_HOLE_SELECTOR/FX_PRIVATE:
    // form fields/secrets/private panels stay native holes; ordinary buttons
    // (memory list cards, shop cards, tabs) are visible UI content and must
    // participate in safe content rasters with their real text/shape.
    'input', 'textarea', 'select', 'option',
    '[contenteditable="true"]', '[data-secret]', '[data-sensitive]',
    '[data-fx-private]', '[hidden]', '[inert]',
    '.secret-field', '.secret-field__input', '.shop-price', '[data-price]',
    '.price', '[data-status-logs]', '.status-logs', '.log-panel', '.log-row',
    '[role="alert"]', '.nc-problem', '[data-status-error]', '.field-error',
    '.cui-ps-popup', '.cui-ps-canvas', '.cui-ps-stage', '.cui-ps-host',
    '.nc-vendor-overlay', '.nc-scroll-overlay', '.nc-decrypt-overlay',
    '.palette-root', '.modal-backdrop', '[role="dialog"]', 'canvas',
    '.model-task-drawer', '.shop-modal', '.speech-fullscreen',
    '.main-header', '.nc-statusbar', '.app-sidebar', '.app-drawer',
    '.hb-tip', '.nc-scope-select-effect', '#scope-panel', '.scope-panel',
    // ASCII widgets (pre/code) are public telemetry; private logs/prompts are
    // excluded by their own containers instead of clearing every pre/code.
    '.status-logs pre', '.log-panel pre', '.nc-ascii', '.nc-ascii-recipe',
    '.nc-ascii-spinner', 'neural-ascii', '.prompt-body', '.prompt-editor',
    '.kv-editor', '.shop-checkout', '.payment', '.speech-editor',
    'iframe', 'object', 'video'
  ].join(',');

  function isIgnoredNode(n) {
    if (!n || !n.classList && !n.tagName) return false;
    var cls = String(n.className || '');
    if (cls.indexOf('cui-ps-canvas') >= 0 ||
        cls.indexOf('cui-ps-host') >= 0 ||
        cls.indexOf('nc-vhs') >= 0 ||
        cls.indexOf('nc-bg') >= 0 ||
        cls.indexOf('nc-vendor-overlay') >= 0 ||
        cls.indexOf('nc-brain__noise') >= 0 ||
        n.hasAttribute('data-neural-bg') ||
        n.hasAttribute('data-neural-brain') ||
        n.hasAttribute('data-neural-brain-noise')) {
      return true;
    }
    var tag = String(n.tagName || '').toUpperCase();
    // Never ignore STYLE/LINK: html2canvas clones the document and needs the
    // stylesheets to render real backgrounds/text (ignoring them produced an
    // almost transparent, text-only raster). Only scripts are inert.
    if (tag === 'SCRIPT') return true;
    if (tag === 'CANVAS') {
      if (cls.indexOf('cui-ps') >= 0 || cls.indexOf('nc-') >= 0) return true;
    }
    if (n.matches && n.matches(SENSITIVE_SELECTOR)) return true;
    return false;
  }

  function elementIndexPath(node) {
    var path = [];
    var cur = node;
    try {
      while (cur && cur.nodeType === 1 && cur.parentNode &&
             cur.parentNode.nodeType === 1) {
        // Match the clone tree too: html2canvas inserts/excludes style and
        // script nodes, so count only real rendered element siblings.
        var sibs = cur.parentNode.children;
        var idx = 0;
        var found = -1;
        for (var i = 0; i < sibs.length; i++) {
          var sib = sibs[i];
          var tag = String((sib && sib.tagName) || '').toUpperCase();
          if (sib === cur) { found = idx; break; }
          if (tag === 'STYLE' || tag === 'SCRIPT') continue;
          idx++;
        }
        path.unshift(found >= 0 ? found : Array.prototype.indexOf.call(sibs, cur));
        cur = cur.parentNode;
      }
    } catch (e) { return []; }
    return path;
  }

  function isContentOnlyIgnoredNode(n) {
    if (!n) return false;
    var tagC = String(n.tagName || '').toUpperCase();
    if (tagC === 'IMG' || tagC === 'SVG' || tagC === 'PICTURE' ||
        tagC === 'VIDEO' || tagC === 'OBJECT' || tagC === 'EMBED' ||
        tagC === 'IFRAME' || tagC === 'CANVAS' || tagC === 'NEURAL-ASCII') {
      return true;
    }
    try {
      if (n.matches && n.matches('.nc-ascii, .nc-ascii-recipe, .nc-ascii-spinner')) {
        return true;
      }
    } catch (eIgnore) {}
    return false;
  }

  function stripContentOnlyClone(clonedDoc, targetMarker, targetPath, scrollParts) {
    try {
      var masked = clonedDoc.querySelectorAll('[data-nc-scroll-mask]');
      for (var mi = 0; mi < masked.length; mi++) {
        masked[mi].removeAttribute('data-nc-scroll-mask');
      }
    } catch (eMask) {}
    var cnode = null;
    try {
      cnode = clonedDoc.querySelector('[data-nc-snap-target="' + targetMarker + '"]');
    } catch (eMarkFind) { cnode = null; }
    if (!cnode) {
      cnode = clonedDoc.documentElement;
      for (var pi = 0; pi < targetPath.length && cnode; pi++) {
        var kids = cnode.children || [];
        var kIdx = 0;
        var nextNode = null;
        for (var ki = 0; ki < kids.length; ki++) {
          var kTag = String((kids[ki] && kids[ki].tagName) || '').toUpperCase();
          if (kTag === 'STYLE' || kTag === 'SCRIPT') continue;
          if (kIdx === targetPath[pi]) { nextNode = kids[ki]; break; }
          kIdx++;
        }
        cnode = nextNode;
      }
    }
    var stripShape = function (node) {
      if (!node || !node.style) return;
      try {
        node.style.setProperty('background', 'transparent', 'important');
        node.style.setProperty('background-color', 'transparent', 'important');
        node.style.setProperty('background-image', 'none', 'important');
        // Particle Scroll keeps real card/control contour lines in the
        // content raster; Decrypt keeps the prior border-stripped contract.
        if (!scrollParts) {
          node.style.setProperty('border-color', 'transparent', 'important');
        }
        node.style.setProperty('box-shadow', 'none', 'important');
        node.style.setProperty('text-shadow', 'none', 'important');
        node.style.setProperty('outline', 'none', 'important');
      } catch (eStrip) {}
    };
    var hideShapeNode = function (node) {
      if (!node || node === cnode || !node.style) return;
      try {
        // Keep the element in the clone layout (visibility/opacity, never
        // display/removal) so following siblings do not shift into holes.
        // Descendant interactive controls stay native visible and are exempt
        // from the CSS mask; excluded sensitive/private/media/ASCII nodes stay
        // layout holes with no pixels in the raster.
        node.style.setProperty('visibility', 'hidden', 'important');
        node.style.setProperty('opacity', '0', 'important');
      } catch (eHide) {}
    };
    if (cnode) {
      stripShape(cnode);
      var cdesc = cnode.querySelectorAll('*');
      for (var ci2 = 0; ci2 < cdesc.length; ci2++) {
        var elD = cdesc[ci2];
        stripShape(elD);
        var tagD = String((elD && elD.tagName) || '').toUpperCase();
        var isDescControl = false;
        if (!scrollParts) {
          try {
            isDescControl = !!(elD.matches && elD.matches('button, a[href]'));
          } catch (eCtrl) {}
        }
        if (isDescControl || isIgnoredNode(elD) || isContentOnlyIgnoredNode(elD)) {
          hideShapeNode(elD);
        }
      }
    }
    var pstyle = clonedDoc.createElement('style');
    pstyle.textContent =
      '*::before,*::after{background:transparent!important;' +
      'background-color:transparent!important;background-image:none!important;' +
      (scrollParts ? '' : 'border-color:transparent!important;') +
      'box-shadow:none!important;}';
    if (clonedDoc.head) clonedDoc.head.appendChild(pstyle);
  }

  var snapshotSeq = 0;
  function snapshot(el, extra) {
    if (!hasCapture() || !el) return Promise.reject(new Error('snapshot unavailable'));
    var elRect = el.getBoundingClientRect();
    var targetPath = elementIndexPath(el);
    var contentOnly = !!(extra && extra.contentOnly);
    var scrollParts = !!(extra && extra.scrollParts);
    var targetMarker = 'nc-snap-' + (++snapshotSeq);
    try { el.setAttribute('data-nc-snap-target', targetMarker); } catch (eMark) {}
    var clearMarker = function () {
      try { if (el.getAttribute('data-nc-snap-target') === targetMarker) el.removeAttribute('data-nc-snap-target'); } catch (eU) {}
    };
    var keepTargetChain = function (n) {
      var p = elementIndexPath(n);
      if (p.length > targetPath.length) return false;
      for (var i = 0; i < p.length; i++) {
        if (p[i] !== targetPath[i]) return false;
      }
      return true;
    };
    var opts = {
      backgroundColor: contentOnly ? null : '#08090b',
      scale: Math.min(1.5, root.devicePixelRatio || 1),
      width: Math.max(1, Math.ceil(elRect.width)),
      height: Math.max(1, Math.ceil(elRect.height)),
      logging: false, useCORS: true,
      ignoreElements: function (n) {
        if (n && keepTargetChain(n)) return false;
        if (contentOnly) {
          try {
            if (n && n.closest &&
                n.closest('[data-nc-snap-target="' + targetMarker + '"]')) return false;
          } catch (eInside) {}
          if (isContentOnlyIgnoredNode(n)) return true;
        }
        return isIgnoredNode(n);
      },
      onclone: function (clonedDoc) {
        try {
          if (contentOnly) stripContentOnlyClone(clonedDoc, targetMarker, targetPath, scrollParts);
          var styles = clonedDoc.querySelectorAll('style');
          for (var si = 0; si < styles.length; si++) {
            var st = styles[si];
            if (st.textContent && st.textContent.indexOf('color-mix') >= 0) {
              st.textContent = st.textContent.replace(
                /color-mix\((?:[^()]|\([^()]*\))*\)/g, 'transparent'
              );
            }
          }
          try {
            var unclip = clonedDoc.querySelectorAll(
              'html, body, #app, .app-shell, .app-shell > main.scroll-area, .nc-page-frame, .nc-frame__content');
            for (var ui = 0; ui < unclip.length; ui++) {
              unclip[ui].style.setProperty('overflow', 'visible', 'important');
              unclip[ui].style.setProperty('height', 'auto', 'important');
              unclip[ui].style.setProperty('max-height', 'none', 'important');
            }
          } catch (eUnclip) {}
          var links = clonedDoc.querySelectorAll('link[rel="stylesheet"]');
          for (var li = 0; li < links.length; li++) {
            var ln = links[li];
            if (ln.href && ln.href.indexOf('liquidglass') >= 0) ln.disabled = true;
          }
          var ps = clonedDoc.createElement('style');
          ps.textContent = 'input::before,input::after,textarea::before,textarea::after,' +
            'select::before,select::after{display:none!important;content:none!important}';
          if (clonedDoc.head) clonedDoc.head.appendChild(ps);
        } catch (e) {}
      }
    };
    if (extra) {
      for (var k in extra) {
        if (k === 'scrollParts') continue;
        opts[k] = extra[k];
      }
    }
    // If extra changed scale, keep explicit box crop in sync.
    opts.width = Math.max(1, Math.ceil(elRect.width));
    opts.height = Math.max(1, Math.ceil(elRect.height));
    // html2canvas clips its clone to a window sized viewport by default:
    // targets inside the fixed-height scroller below the fold need a clone
    // window tall/wide enough for their real document bounds.
    try {
      var scrollX = root.scrollX || root.pageXOffset || 0;
      var scrollY = root.scrollY || root.pageYOffset || 0;
      opts.windowWidth = Math.max(root.innerWidth || 0,
        Math.ceil(elRect.right + scrollX + 16));
      opts.windowHeight = Math.max(root.innerHeight || 0,
        Math.ceil(elRect.bottom + scrollY + 16));
    } catch (eWin) {}
    var capturePromise;
    try {
      capturePromise = root.html2canvas(el, opts);
    } catch (eStart) {
      clearMarker();
      return Promise.reject(eStart);
    }
    return capturePromise.then(function (canvas) {
      clearMarker();
      // Guarantee sensitive holes even if a nested implementation ignored it:
      // live DOM stays visible behind transparent areas.
      try {
        var er = el.getBoundingClientRect();
        var sx = canvas.width / Math.max(1, er.width);
        var sy = canvas.height / Math.max(1, er.height);
        var cctx = canvas.getContext('2d');
        if (cctx) {
          // html2canvas leaves a translated transform/state on the returned
          // context; reset to canvas pixel space before punching holes.
          cctx.save();
          cctx.setTransform(1, 0, 0, 1, 0, 0);
          cctx.globalCompositeOperation = 'source-over';
          cctx.globalAlpha = 1;
          cctx.filter = 'none';
          var sensitive = el.querySelectorAll(SENSITIVE_SELECTOR);
          for (var ci = 0; ci < sensitive.length; ci++) {
            var cr = sensitive[ci].getBoundingClientRect();
            if (cr.width < 1 || cr.height < 1) continue;
            cctx.clearRect(
              Math.floor((cr.left - er.left) * sx) - 1,
              Math.floor((cr.top - er.top) * sy) - 1,
              Math.ceil(cr.width * sx) + 2,
              Math.ceil(cr.height * sy) + 2
            );
          }
          cctx.restore();
        }
      } catch (e) {}
      return canvas;
    }, function (err) {
      clearMarker();
      throw err;
    });
  }

  function drawSnapshotTo(source, snap) {
    source.width = snap.width;
    source.height = snap.height;
    var ctx = source.getContext('2d');
    ctx.clearRect(0, 0, source.width, source.height);
    ctx.drawImage(snap, 0, 0);
  }

  root.NeuralVendor = {
    ready: ready,
    hasCanvasUI: hasCanvasUI,
    hasCapture: hasCapture,
    loadGraphics: loadGraphics,
    snapshot: snapshot,
    drawSnapshotTo: drawSnapshotTo,
    createParticleSelect: function (elements, options) {
      return root.CanvasUI ? root.CanvasUI.createParticleSelect(elements, options) : null;
    },
    createVHS: function (elements, options) {
      return root.CanvasUI ? root.CanvasUI.createVHS(elements, options) : null;
    },
    createDecryptReveal: function (elements, options) {
      return root.CanvasUI ? root.CanvasUI.createDecryptReveal(elements, options) : null;
    },
    createParticleScroll: function (elements, options) {
      return root.CanvasUI ? root.CanvasUI.createParticleScroll(elements, options) : null;
    }
  };
})(typeof window === 'undefined' ? globalThis : window);
