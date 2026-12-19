/* P01 boot failure visibility: if the main admin bundle cannot load or mount,
 * explain the problem and offer a retry instead of an endless splash. This
 * script only observes the static splash; it has no dependencies and never
 * touches product data. */
(function () {
  'use strict';
  if (typeof window === 'undefined' || typeof document === 'undefined') return;
  var started = Date.now();
  var failed = false;
  function showFailure(message) {
    if (failed) return;
    if (document.body && document.body.classList.contains('app-ready')) return;
    failed = true;
    var splash = document.querySelector('[data-boot-loading]');
    if (!splash) return;
    var box = splash.querySelector('[data-boot-fallback]');
    if (!box) return;
    box.hidden = false;
    box.textContent = '';
    var msg = document.createElement('div');
    msg.textContent = message || 'Не удалось загрузить админку. Проверьте соединение и попробуйте снова.';
    box.appendChild(msg);
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'boot-splash__retry';
    btn.textContent = 'Повторить';
    btn.addEventListener('click', function () { window.location.reload(); });
    box.appendChild(btn);
    try {
      if (window.dispatchEvent) {
        window.dispatchEvent(new CustomEvent('adminbot-boot-error'));
      }
    } catch (e) {}
    if (splash.classList) splash.classList.add('is-error');
  }
  window.addEventListener('error', function (ev) {
    var t = ev && ev.target;
    if (!t || String(t.tagName || '').toUpperCase() !== 'SCRIPT') return;
    var src = String(t.src || '');
    if (src.indexOf('/web/app.js') >= 0 ||
        src.indexOf('vue.global.prod.min.js') >= 0 ||
        src.indexOf('telegram-web-app.js') >= 0) {
      showFailure('Не удалось загрузить основной файл админки. Проверьте соединение или обновите приложение.');
    }
  }, true);
  window.addEventListener('unhandledrejection', function () {
    // Application code reports its own errors; only catch a boot failure when
    // the shell has not become ready yet.
    if (Date.now() - started > 2500) {
      try {
        if (!document.body || !document.body.classList.contains('app-ready')) {
          // A rejection alone is not proof of boot failure; wait for timeout.
        }
      } catch (e) {}
    }
  });
  var deadline = 12000;
  var deadlineTimer = setTimeout(function () {
    try {
      if (document.body && document.body.classList.contains('app-ready')) return;
      // Even a mounted shell that never reached app-ready (stuck auth/context
      // request) keeps this splash; explain the slow start and offer retry.
      // Once app-ready fires, the CSS hides the splash automatically.
      showFailure('Админка долго не открывается. Проверьте соединение и попробуйте повторить.');
    } catch (e) {
      showFailure('Админка долго не открывается. Попробуйте повторить.');
    }
  }, deadline);
  window.addEventListener('adminbot-app-ready', function () {
    clearTimeout(deadlineTimer);
    failed = false;
    try {
      var splash = document.querySelector('[data-boot-loading]');
      if (splash) {
        if (splash.classList) splash.classList.remove('is-error');
        var box = splash.querySelector('[data-boot-fallback]');
        if (box) { box.hidden = true; box.textContent = ''; }
      }
    } catch (e) {}
  });
})();
