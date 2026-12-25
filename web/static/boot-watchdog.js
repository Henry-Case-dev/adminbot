/* P01 boot failure visibility: if the main admin bundle cannot load or mount,
 * explain the problem and offer a retry instead of an endless splash. This
 * script only observes the static splash; it has no dependencies and never
 * touches product data. */
(function () {
  'use strict';
  if (typeof window === 'undefined' || typeof document === 'undefined') return;
  var started = Date.now();
  var failed = false;
  var deadline = 12000;
  var deadlineTimer = null;

  function clearFailureUi() {
    try {
      var splash = document.querySelector('[data-boot-loading]');
      if (!splash) return;
      if (splash.classList) splash.classList.remove('is-error');
      var box = splash.querySelector('[data-boot-fallback]');
      if (box) { box.hidden = true; box.textContent = ''; }
    } catch (e) {}
  }

  function armDeadline() {
    if (deadlineTimer) clearTimeout(deadlineTimer);
    deadlineTimer = setTimeout(function () {
      try {
        if (document.body && document.body.classList.contains('app-ready')) return;
        // Even a mounted shell that never reached app-ready (stuck auth/context
        // request) keeps this splash; explain the concrete boot stage that did
        // not finish and offer retry. Bounded request timeouts in app.js report
        // auth/access stages earlier via the in-app retry banner.
        // Once app-ready fires, the CSS hides the splash automatically.
        var stage = window.__adminbotBootStage || null;
        var label = stage && stage.label ? String(stage.label) : '';
        if (label) {
          showFailure('Админка не открылась: не удалось завершить этап «'
            + label + '». Проверьте соединение и попробуйте повторить.');
        } else {
          showFailure('Админка долго не открывается. Проверьте соединение и попробуйте повторить.');
        }
      } catch (e) {
        showFailure('Админка долго не открывается. Попробуйте повторить.');
      }
    }, deadline);
  }

  function retryBoot() {
    var hook = (typeof window.__adminbotBootRetry === 'function')
      ? window.__adminbotBootRetry : null;
    if (hook) {
      failed = false;
      clearFailureUi();
      armDeadline();
      try {
        hook();
        return;
      } catch (eHook) {
        showFailure('Не удалось повторить запуск админки. Обновите приложение.');
        return;
      }
    }
    window.location.reload();
  }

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
    btn.addEventListener('click', retryBoot);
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
  armDeadline();
  window.addEventListener('adminbot-app-ready', function () {
    if (deadlineTimer) clearTimeout(deadlineTimer);
    deadlineTimer = null;
    failed = false;
    clearFailureUi();
  });
})();
