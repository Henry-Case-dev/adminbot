/* Boot ghost — narrow adaptation of ascii.rest `not-found` ghost renderer.
 * Upstream: https://github.com/bas3line/ascii
 * Revision: 5f46144f3071fa83353db60fa50902520ae1eabc, MIT (LICENSE in
 * web/static/neural/vendor/ascii-rest/LICENSE).
 *
 * Extracted from original not-found: BODY/HEMS pixel shape (GW=8), EYES,
 * half-row bob, 9 s horizontal trajectory (18 columns), 4 Hz hem alternation,
 * 15 fps cadence. The 404 digits/title/message rows are intentionally omitted
 * for the Adminbot startup loader; no substitute animation is introduced.
 */
(function (root) {
  'use strict';
  var COLS = 60, ROWS = 7;
  var BODY = [
    '..####..', '.######.', '########', '########', '########',
    '########', '########', '########', '########'
  ];
  var HEMS = ['.##..##.', '#..##..#'];
  var GW = 8, EYES = [1, 5], PERIOD = 9, FPS = 15;

  function frame(t) {
    var px = new Uint8Array(COLS * ROWS * 2);
    var ph = (t / PERIOD) * Math.PI * 2;
    var gx = Math.round(COLS / 2 - GW / 2 + 18 * Math.sin(ph));
    var gy = 1 + Math.round(Math.sin((t / 1.5) * Math.PI * 2));
    var look = Math.cos(ph) >= 0 ? 1 : 0;
    var shape = BODY.concat(HEMS[Math.floor(t * 4) % 2]);
    for (var y = 0; y < shape.length; y++) {
      for (var x = 0; x < GW; x++) {
        if (shape[y].charAt(x) === '#') {
          var r = gy + y;
          if (r >= 0 && r < ROWS * 2 && gx + x >= 0 && gx + x < COLS) {
            px[r * COLS + gx + x] = 1;
          }
        }
      }
    }
    var ey = ((gy + 3) >> 1) << 1;
    for (var ei = 0; ei < EYES.length; ei++) {
      var ex = gx + EYES[ei];
      for (var eyy = 0; eyy < 4; eyy++) {
        var rr = ey + eyy;
        if (rr < 0 || rr >= ROWS * 2) continue;
        if (ex >= 0 && ex < COLS) px[rr * COLS + ex] = 0;
        if (ex + 1 >= 0 && ex + 1 < COLS) px[rr * COLS + ex + 1] = 0;
      }
      if (ex + look >= 0 && ex + look < COLS && ey + 3 < ROWS * 2) {
        px[(ey + 3) * COLS + ex + look] = 1;
      }
    }
    var lines = [];
    for (var row = 0; row < ROWS; row++) {
      var line = '';
      for (var c = 0; c < COLS; c++) {
        var a = px[2 * row * COLS + c];
        var b = px[(2 * row + 1) * COLS + c];
        line += a && b ? '█' : a ? '▀' : b ? '▄' : ' ';
      }
      lines.push(line);
    }
    return lines.join('\n');
  }

  root.BootGhost = { frame: frame, staticFrame: function () { return frame(0); },
    FPS: FPS, COLS: COLS, ROWS: ROWS };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = root.BootGhost;
  }
  if (typeof document === 'undefined') return;
  // R05-PERF: full CSS is preloaded and non-blocking; activate it after the
  // splash has had its first paint so the shell/ghost appear immediately.
  function activateBootStylesNow() {
    if (root.__adminbotStylesActivated) return false;
    try {
      var links = document.querySelectorAll('link[data-boot-style]');
      if (!links.length) return false;
      root.__adminbotStylesActivated = true;
      for (var i = 0; i < links.length; i++) {
        links[i].disabled = false;
        if (links[i].getAttribute('media') !== 'all') links[i].setAttribute('media', 'all');
      }
      return true;
    } catch (e) { return false; }
  }
  var styleRaf = 0;
  function activateBootStyles() {
    if (root.__adminbotStylesActivated) return;
    if (activateBootStylesNow()) return;
    if (styleRaf) return;
    if (typeof requestAnimationFrame !== 'function') {
      setTimeout(function () { styleRaf = 0; activateBootStyles(); }, 30);
      return;
    }
    styleRaf = requestAnimationFrame(function () {
      styleRaf = requestAnimationFrame(function () {
        styleRaf = 0;
        activateBootStylesNow();
      });
    });
  }
  root.__adminbotActivateStyles = activateBootStyles;
  // Full CSS is intentionally NOT fetched until app.js schedules it (after
  // the app bundle is executing); a bounded fallback keeps standalone pages
  // styled if app.js fails to boot.
  setTimeout(activateBootStyles, 4000);

  var el = document.querySelector('[data-boot-ghost]');
  if (!el) {
    // Async script may execute while the parser has not reached the splash
    // element yet; keep it in the critical path without waiting for deferred
    // app bundles.
    var waitTries = 0;
    var waitForGhost = function () {
      var found = document.querySelector('[data-boot-ghost]');
      if (found) { startGhost(found); return; }
      waitTries++;
      if (waitTries < 600 && typeof requestAnimationFrame === 'function') {
        requestAnimationFrame(waitForGhost);
      } else if (typeof setTimeout === 'function') {
        setTimeout(function () {
          var later = document.querySelector('[data-boot-ghost]');
          if (later) startGhost(later);
        }, 30);
      }
    };
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(waitForGhost);
    else setTimeout(waitForGhost, 0);
    return;
  }
  startGhost(el);

  function startGhost(el) {
  if (el.__bootGhostStarted) return;
  el.__bootGhostStarted = true;
  var reduced = null;
  try { reduced = root.matchMedia ? root.matchMedia('(prefers-reduced-motion: reduce)') : null; } catch (e) {}
  var raf = 0, last = 0, t = 0, stopped = false;
  function draw(tt) {
    try { el.textContent = frame(tt); } catch (e) { el.textContent = frame(0); }
    try {
      if (!root.__adminbotGhostFirstFrame) {
        root.__adminbotGhostFirstFrame = true;
        if (root.performance && root.performance.mark) root.performance.mark('adminbot:ghost-first-frame');
      }
    } catch (eMark) {}
  }
  function isReady() {
    try { return !!(document.body && document.body.classList.contains('app-ready')); }
    catch (e) { return false; }
  }
  function stop() {
    stopped = true;
    if (raf) { cancelAnimationFrame(raf); raf = 0; }
    document.removeEventListener('visibilitychange', onVisibility);
    root.removeEventListener('adminbot-app-ready', stop);
    root.removeEventListener('adminbot-boot-error', onError);
    if (reduced && reduced.removeEventListener) reduced.removeEventListener('change', onMotion);
  }
  function onVisibility() {
    if (stopped) return;
    if (document.hidden) {
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
    } else if (!raf) {
      last = performance.now();
      raf = requestAnimationFrame(tick);
    }
  }
  function onMotion() {
    if (stopped) return;
    if (reduced && reduced.matches) {
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
      draw(0);
    } else if (!raf && !document.hidden) {
      last = performance.now();
      raf = requestAnimationFrame(tick);
    }
  }
  function onError() {
    if (stopped) return;
    stop();
    draw(0);
  }
  function tick(now) {
    if (stopped) return;
    if (isReady()) { stop(); return; }
    if (document.hidden || (reduced && reduced.matches)) { raf = 0; return; }
    var dt = now - last;
    if (dt < 1000 / FPS - 2) {
      raf = requestAnimationFrame(tick);
      return;
    }
    last = now;
    t += Math.min(dt, 100) / 1000;
    draw(t);
    raf = requestAnimationFrame(tick);
  }
  root.BootGhost.isRunning = function () { return !stopped && !!raf; };
  root.BootGhost.isStopped = function () { return stopped; };
  draw(0);
  if (isReady()) { stop(); return; }
  root.addEventListener('adminbot-app-ready', stop);
  root.addEventListener('adminbot-boot-error', onError);
  document.addEventListener('visibilitychange', onVisibility);
  if (reduced && reduced.addEventListener) reduced.addEventListener('change', onMotion);
  if (reduced && reduced.matches) {
    draw(0);
  } else if (!document.hidden) {
    last = performance.now();
    raf = requestAnimationFrame(tick);
  }
  }
})(typeof window === 'undefined' ? globalThis : window);
