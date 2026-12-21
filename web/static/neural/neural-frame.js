/* Neural Console — structural window geometry.
 *
 * Four variants of one family, adapted from the Dead Space / STRUCTURING
 * ELEMENTS reference grammar: a long top structural band, an asymmetric
 * step or diagonal cut, one thin continuous inner contour and a bottom band.
 * No rounded card, no four corner brackets, no glow in the normal state.
 *
 * The geometry is computed from the real CSS box on ResizeObserver, so line
 * thickness and cut sizes stay stable while long horizontals stretch.
 * Original implementation for Adminbot; no external dependencies.
 */
(function (root) {
  'use strict';

  function paths(w, h, variant) {
    variant = variant || 'wide';
    var compact = w < 460;
    var flatTop = variant === 'vertical-flat';
    var vertical = variant === 'vertical' || flatTop;
    var c = compact ? 8 : 12;          // main cut
    var a = compact ? 10 : 17;         // step drop
    var top = flatTop ? (compact ? 15 : 18)
      : (compact ? 29 : 34);           // top structural reserve
    var bottom = compact ? 12 : 17;    // bottom band
    var left = 8;
    var right = Math.max(left + 8, w - 8);
    var y = top + 7;                   // inner contour top
    var z = Math.max(y + 10, h - bottom - 5);
    var knee = Math.round(w * (variant === 'vertical' ? 0.58 : 0.63));
    var cap = Math.min(Math.round(w * 0.37), compact ? 145 : 240);
    var lowCut = variant === 'diagnostic' && !compact
      ? Math.max(8, Math.min(44, Math.round(h * 0.13))) : c;
    var rightCut = vertical && !compact ? 24 : c;
    var footK = variant === 'composite'
      ? Math.round(w * 0.56) : Math.round(w * 0.28);

    var innerTop;
    if (flatTop) {
      innerTop = 'M ' + left + ' ' + (y + c) +
        ' L ' + (left + c) + ' ' + y +
        ' H ' + (right - c) +
        ' L ' + right + ' ' + (y + c);
    } else if (variant === 'vertical') {
      innerTop = 'M ' + left + ' ' + (y + c) +
        ' L ' + (left + c) + ' ' + y +
        ' H ' + (cap - 6) +
        ' L ' + (cap + 4) + ' ' + (y - a) +
        ' H ' + (cap + a + 8) +
        ' L ' + (cap + 2 * a + 8) + ' ' + y +
        ' H ' + (right - c) +
        ' L ' + right + ' ' + (y + c);
    } else if (variant === 'composite') {
      innerTop = 'M ' + left + ' ' + (y + c) +
        ' L ' + (left + c) + ' ' + y +
        ' H ' + (right - 3 * c) +
        ' L ' + (right - 2 * c) + ' ' + (y - c) +
        ' H ' + (right - c) +
        ' L ' + right + ' ' + y;
    } else {
      innerTop = 'M ' + left + ' ' + (y + c) +
        ' L ' + (left + c) + ' ' + y +
        ' H ' + (knee - a) +
        ' L ' + knee + ' ' + (y - a) +
        ' H ' + (right - c) +
        ' L ' + right + ' ' + (y - a + c);
    }
    var innerBottom;
    if (variant === 'composite') {
      innerBottom = 'V ' + (z - c) +
        ' L ' + (right - c) + ' ' + z +
        ' H ' + (footK + a) +
        ' L ' + footK + ' ' + (z - a) +
        ' H ' + (left + c) +
        ' L ' + left + ' ' + (z - a - c) + ' Z';
    } else {
      innerBottom = 'V ' + (z - rightCut) +
        ' L ' + (right - rightCut) + ' ' + z +
        ' H ' + (left + lowCut) +
        ' L ' + left + ' ' + (z - lowCut) + ' Z';
    }
    var inner = innerTop + innerBottom;

    var topBand;
    if (flatTop) {
      topBand = 'M 0 ' + c + ' L ' + c + ' 0 H ' + (w - c) +
        ' L ' + w + ' ' + c +
        ' V ' + top +
        ' L ' + (w - c) + ' ' + (top - 4) +
        ' H ' + c +
        ' L 0 ' + (top - 4) + ' Z';
    } else if (variant === 'vertical') {
      topBand = 'M 0 8 L ' + c + ' 0 H ' + (cap + a) +
        ' L ' + (cap + 2 * a) + ' ' + a +
        ' V ' + top +
        ' L ' + (cap + a) + ' ' + (top - a) +
        ' H ' + (cap + 4) +
        ' L ' + (cap - 6) + ' ' + (top - 3) +
        ' H 0 Z';
    } else if (variant === 'composite') {
      topBand = 'M 0 ' + c + ' L ' + c + ' ' + Math.round(a / 2) +
        ' H ' + (w - 3 * c) +
        ' L ' + (w - 2 * c) + ' 0' +
        ' H ' + (w - c) +
        ' L ' + w + ' ' + c +
        ' V ' + (top - 5) +
        ' L ' + (w - c) + ' ' + (top - 14) +
        ' H ' + (w - 2 * c) +
        ' L ' + (w - 3 * c) + ' ' + (top - 4) +
        ' H ' + c +
        ' L 0 ' + (top + 3) + ' Z';
    } else {
      topBand = 'M 0 ' + c + ' L ' + c + ' 0 H ' + cap +
        ' L ' + (cap + a) + ' ' + a +
        ' H ' + w +
        ' V ' + top +
        ' L ' + (w - c) + ' ' + (top - 9) +
        ' H ' + knee +
        ' L ' + (knee - a) + ' ' + (top + 3) +
        ' H ' + c +
        ' V ' + (top + 7) +
        ' L 0 ' + top + ' Z';
    }

    var bottomBand;
    if (variant === 'composite') {
      bottomBand = 'M 0 ' + (h - bottom - a - 5) +
        ' L ' + c + ' ' + (h - bottom - a) +
        ' H ' + footK +
        ' L ' + (footK + a) + ' ' + (h - bottom) +
        ' H ' + (w - c) +
        ' L ' + w + ' ' + (h - bottom - 7) +
        ' V ' + (h - c) +
        ' L ' + (w - c) + ' ' + h +
        ' H ' + footK +
        ' L ' + (footK - a) + ' ' + (h - a) +
        ' H ' + c +
        ' L 0 ' + (h - a - c) + ' Z';
    } else if (vertical) {
      bottomBand = 'M 0 ' + (h - bottom - 5) +
        ' L ' + c + ' ' + (h - bottom) +
        ' H ' + (w - rightCut - 2 * a) +
        ' L ' + (w - rightCut - a) + ' ' + (h - bottom - 7) +
        ' H ' + (w - rightCut - 5) +
        ' L ' + (w - rightCut - a - 5) + ' ' + h +
        ' H ' + c +
        ' L 0 ' + (h - c) + ' Z';
    } else {
      var start = variant === 'diagnostic' ? lowCut : 0;
      bottomBand = 'M ' + start + ' ' + (h - bottom - 5) +
        ' L ' + (start + c) + ' ' + (h - bottom) +
        ' H ' + footK +
        ' L ' + (footK + a) + ' ' + (h - bottom - 7) +
        ' H ' + (w - c) +
        ' L ' + w + ' ' + (h - bottom - 1) +
        ' V ' + (h - c) +
        ' L ' + (w - c) + ' ' + h +
        ' H ' + (start + c) + ' Z';
    }
    return { inner: inner, topBand: topBand, bottomBand: bottomBand };
  }

  function attachFrame(el) {
    var svg = el.querySelector('.nc-geometry');
    if (!svg || !el.getBoundingClientRect) return function () {};
    var last = '';
    var draw = function () {
      var r = el.getBoundingClientRect();
      var w = Math.round(r.width);
      var h = Math.round(r.height);
      if (w < 80 || h < 80) return;
      var key = w + 'x' + h + ':' + (el.dataset.variant || 'wide');
      if (key === last) return;
      last = key;
      svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
      svg.setAttribute('preserveAspectRatio', 'none');
      var p = paths(w, h, el.dataset.variant);
      for (var k in p) {
        if (!Object.prototype.hasOwnProperty.call(p, k)) continue;
        var node = svg.querySelector('[data-part="' + k + '"]');
        if (node) node.setAttribute('d', p[k]);
      }
    };
    var ro = null;
    if (typeof ResizeObserver === 'function') {
      ro = new ResizeObserver(draw);
      ro.observe(el);
    }
    draw();
    return function () {
      if (ro) ro.disconnect();
    };
  }

  root.NeuralFrame = { paths: paths, attachFrame: attachFrame };
})(typeof window === 'undefined' ? globalThis : window);
