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
    var opts = {
      backgroundColor: '#08090b',
      scale: Math.min(1.5, root.devicePixelRatio || 1),
      logging: false, useCORS: true,
      ignoreElements: function (n) {
        if (!n || !n.classList) return false;
        return n.classList.contains('nc-bg') ||
          n.classList.contains('nc-vhs') ||
          n.classList.contains('nc-vendor-overlay') ||
          n.hasAttribute('data-neural-bg');
      }
    };
    if (extra) for (var k in extra) opts[k] = extra[k];
    return root.html2canvas(el, opts);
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
