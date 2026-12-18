/* Neural Console — thin adapters around the original vendored engines
 * (Canvas UI Vanilla WebGL components and ascii.rest pieces) and a bounded
 * raster-capture fallback when native HTML-in-Canvas is unavailable.
 * No design effect algorithm is reimplemented here.
 */
(function (root) {
  'use strict';

  function ready() {
    return !!(root.CanvasUI && root.html2canvas);
  }

  function snapshot(el, extra) {
    if (!root.html2canvas || !el) return Promise.reject(new Error('snapshot unavailable'));
    // html2canvas 1.4.1 cannot parse CSS color-mix(); sanitize known runtime
    // sheets for the capture only and restore them immediately after.
    var restore = [];
    try {
      var styleEls = document.querySelectorAll('style');
      for (var si = 0; si < styleEls.length; si++) {
        var se = styleEls[si];
        var oldText = se.textContent || '';
        if (oldText.indexOf('color-mix') < 0) continue;
        var newText = oldText.replace(
          /color-mix\((?:[^()]|\([^()]*\))*\)/g,
          'transparent'
        );
        se.textContent = newText;
        (function (node, text) { restore.push(function () { node.textContent = text; }); })(se, oldText);
      }
      var links = document.querySelectorAll('link[rel="stylesheet"]');
      for (var li = 0; li < links.length; li++) {
        var ln = links[li];
        if (!ln.href || ln.href.indexOf('liquidglass') < 0) continue;
        var prev = ln.disabled;
        ln.disabled = true;
        (function (node, val) { restore.push(function () { node.disabled = val; }); })(ln, prev);
      }
    } catch (e) {}
    var opts = {
      backgroundColor: '#08090b',
      scale: Math.min(1.5, root.devicePixelRatio || 1),
      logging: false, useCORS: true,
      ignoreElements: function (n) {
        if (!n || !n.classList) return false;
        var cls = String(n.className || '');
        // Never clone/getContext('2d') on live effect canvases: a canvas is
        // single-context, and html2canvas would poison ParticleSelect's
        // WebGL2 context (or other live GPU layers) before the first open.
        if (cls.indexOf('cui-ps-canvas') >= 0 ||
            cls.indexOf('cui-ps-host') >= 0 ||
            cls.indexOf('nc-vhs') >= 0 ||
            cls.indexOf('nc-bg') >= 0 ||
            cls.indexOf('nc-vendor-overlay') >= 0 ||
            n.hasAttribute('data-neural-bg') ||
            n.hasAttribute('data-neural-brain')) {
          return true;
        }
        if (String(n.tagName || '').toUpperCase() === 'CANVAS') {
          if (cls.indexOf('cui-ps') >= 0 || cls.indexOf('nc-') >= 0) return true;
        }
        return false;
      }
    };
    // html2canvas 1.4.1 fails parsing ::before/::after content on form
    // controls; hide these pseudo elements only for the capture.
    var pseudoStyle = document.createElement('style');
    pseudoStyle.id = 'nc-snapshot-pseudo';
    pseudoStyle.textContent = 'input::before,input::after,textarea::before,textarea::after,select::before,select::after{display:none!important;content:none!important}';
    document.head.appendChild(pseudoStyle);
    restore.push(function () { if (pseudoStyle.parentNode) pseudoStyle.parentNode.removeChild(pseudoStyle); });
    if (extra) for (var k in extra) opts[k] = extra[k];
    return root.html2canvas(el, opts).then(function (canvas) {
      // Leave live form controls visible behind transparent holes: the VHS
      // shader preserves alpha, while the surrounding UI stays opaque.
      try {
        var er = el.getBoundingClientRect();
        var sx = canvas.width / Math.max(1, er.width);
        var sy = canvas.height / Math.max(1, er.height);
        var cctx = canvas.getContext('2d');
        var controls = el.querySelectorAll('input,textarea,select');
        for (var ci = 0; ci < controls.length; ci++) {
          var cr = controls[ci].getBoundingClientRect();
          if (cr.width < 2 || cr.height < 2) continue;
          cctx.clearRect(
            Math.floor((cr.left - er.left) * sx) - 1,
            Math.floor((cr.top - er.top) * sy) - 1,
            Math.ceil(cr.width * sx) + 2,
            Math.ceil(cr.height * sy) + 2
          );
        }
      } catch (e) {}
      return canvas;
    }).finally(function () {
      for (var j = 0; j < restore.length; j++) {
        try { restore[j](); } catch (e) {}
      }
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
