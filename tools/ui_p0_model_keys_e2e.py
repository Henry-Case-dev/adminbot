# -*- coding: utf-8 -*-
"""P0 25.12.2026 — браузерная приёмка формы моделей/ключей.

Реальные web/index.html + web/app.js + web/static/app.css; /api/* — route-стабы
Playwright (тот же приём, что tools/ui_vision_ui_e2e.py). Проверяются 10
пользовательских сценариев P0 §14 на desktop и mobile:

  1. маска сохранённого ключа внутри поля (не плашка, не raw secret);
  2. ввод нового ключа скрыт, глаз работает только для нового значения;
  3. «Проверить» проверяет видимый черновик (draft=true) без сохранения;
  4. «Сохранить» отправляет адрес/модель/ключ ОДНИМ пакетом, маска
     обновляется, после reload секрет не возвращается браузеру;
  5. «Отмена» сбрасывает черновик;
  6. различимые ошибки: авторизация/баланс/лимит/недоступность;
  7. основная недоступна, резерв работает — карточки и роль показывают оба
     состояния;
  8. произвольное подключение (свой провайдер/URL/модель/ключ) создаётся
     через единое поле ключа;
  9. desktop + mobile (320/360/390), без горизонтальной прокрутки;
  10. индикация «Есть несохраненные изменения» и неактивная «Сохранить».

Запуск: python tools/ui_p0_model_keys_e2e.py --json out.json --shots dir
"""
import argparse
import copy
import json
import os
import re
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
os.chdir(REPO)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

import ui_round1025_matrix as M  # noqa: E402

PORT = 8876
BASE = "http://127.0.0.1:%d" % PORT
SECRET_SENTINEL = "sk-p0-very-secret-7777"
OLD_LAST4 = "349c"
NEW_LAST4 = "7777"

SDK_STUB = """
try { sessionStorage.setItem('adminbot.initData',
  'user=%7B%22id%22%3A5885953495%7D&hash=audit'); } catch (e) {}
window.Telegram = { WebApp: {
  initData: 'user=%7B%22id%22%3A5885953495%7D&hash=audit',
  initDataUnsafe: { user: { id: 5885953495, first_name: 'Audit' } },
  platform: 'android', version: '9.0', colorScheme: 'dark', themeParams: {},
  get viewportStableHeight() { return Math.max(0, (window.innerHeight || 800) - 56); },
  isExpanded: true, isFullscreen: false,
  safeAreaInset: { top: 0, bottom: 0, left: 0, right: 0 },
  contentSafeAreaInset: { top: 0, bottom: 0, left: 0, right: 0 },
  ready() {}, expand() {}, close() {},
  setHeaderColor() {}, setBackgroundColor() {}, setBottomBarColor() {},
  requestFullscreen() {}, exitFullscreen() {},
  disableVerticalSwipes() {}, enableClosingConfirmation() {},
  onEvent() {}, offEvent() {},
  openLink() {}, openTelegramLink() {}, showAlert() {}, showConfirm() {},
  BackButton: { isVisible: false, show() {}, hide() {}, onClick() {}, offClick() {} },
  MainButton: { show() {}, hide() {}, onClick() {}, offClick() {} },
  HapticFeedback: { impactOccurred() {}, notificationOccurred() {} },
} };
"""


def _item(cfg, key):
    for it in cfg.get("items", []):
        if it.get("key") == key:
            return it
    return None


def _set_item(cfg, key, value):
    it = _item(cfg, key)
    if it is None:
        return
    it["value"] = value


CONFIG = copy.deepcopy(M.CONFIG_STUB)
_set_item(CONFIG, "models.llm_display_name", "Моя основная")
_set_item(CONFIG, "models.llm_base_url", "https://old.example/v1")
_set_item(CONFIG, "models.llm_model_name", "old-model")
_set_item(CONFIG, "keys.llm_api_key",
          {"configured": True, "last4": OLD_LAST4})
_set_item(CONFIG, "models.llm_fallback_base_url", "https://reserve.example/v1")
_set_item(CONFIG, "models.llm_fallback_model", "reserve-model")
_set_item(CONFIG, "keys.llm_fallback_api_key",
          {"configured": True, "last4": "bbbb"})

CONNECTIONS = []
ROUTING = {
    "text_routing": {"enabled": True, "roles": [
        {"role": "answers", "label": "Основная модель", "configured": True,
         "inherits_answers": False,
         "profiles": [
             {"id": "answers.primary", "name": "answers.primary",
              "configured": True, "model": "old-model",
              "provider": "old.example", "base_url": "https://old.example/v1",
              "role": "answers", "slot": "answers.primary"},
             {"id": "answers.reserve", "name": "answers.reserve",
              "configured": True, "model": "reserve-model",
              "provider": "reserve.example",
              "base_url": "https://reserve.example/v1",
              "role": "answers", "slot": "answers.reserve"},
         ],
         "chain": [
             {"configured": True, "model": "old-model",
              "provider": "old.example",
              "base_url": "https://old.example/v1"},
             {"configured": True, "model": "reserve-model",
              "provider": "reserve.example",
              "base_url": "https://reserve.example/v1"},
         ]},
        {"role": "service", "label": "Служебная модель", "configured": False,
         "inherits_answers": True,
         "profiles": [{"configured": False}], "chain": []},
    ]},
    "text_tasks": [],
    "connections": CONNECTIONS,
    "effective_slots": {},
    "runtime": {"active": "", "active_reserve": False, "model": "",
                "provider": "", "primary_model": "", "primary_provider": "",
                "reserve_model": "", "reserve_provider": "",
                "reason_category": "", "reason_message": "", "at": None,
                "source": ""},
}

STATE = {
    "probe": "ok",           # ok|auth|balance|rate|timeout
    "models_mode": "ok",     # ok|error
    "llm_calls": [],
    "models_calls": [],
    "config_posts": [],
    "connection_posts": [],
}


def _probe_response(payload):
    mode = STATE["probe"]
    model = payload.get("model") or ""
    if mode == "ok":
        return {"ok": True, "http_status": 200, "latency_ms": 128,
                "model": model, "checked_at": "2026-12-25T06:00:00+00:00",
                "draft": bool(payload.get("draft"))}
    if mode == "auth":
        return {"ok": False, "http_status": 401, "latency_ms": 95,
                "error_category": "auth", "error_code": "invalid_api_key",
                "request_id": "req-auth-1",
                "user_message": "Провайдер отклонил API-ключ. Проверьте правильность ключа.",
                "error": "{\"error\":{\"code\":\"invalid_api_key\"}}",
                "checked_at": "2026-12-25T06:00:01+00:00"}
    if mode == "balance":
        return {"ok": False, "http_status": 402, "latency_ms": 88,
                "error_category": "insufficient_balance",
                "error_code": "insufficient_balance",
                "request_id": "req-bal-1",
                "user_message": "На балансе провайдера недостаточно средств. Пополните баланс.",
                "checked_at": "2026-12-25T06:00:02+00:00"}
    if mode == "rate":
        return {"ok": False, "http_status": 429, "latency_ms": 73,
                "error_category": "rate_limit", "error_code": "rate_limit",
                "retry_after_seconds": 30, "request_id": "req-rate-1",
                "user_message": "Превышен лимит запросов. Повторите попытку через 30 секунд.",
                "checked_at": "2026-12-25T06:00:03+00:00"}
    return {"ok": False, "http_status": 503, "latency_ms": 210,
            "error_category": "server_error", "error_code": "upstream_503",
            "request_id": "req-503-1",
            "user_message": "На стороне провайдера произошла ошибка. Повторите попытку позже.",
            "checked_at": "2026-12-25T06:00:04+00:00"}


def _apply_config_post(body):
    items = body.get("items") or []
    updated = []
    for it in items:
        key = it.get("key")
        val = it.get("value")
        if not key:
            continue
        updated.append(key)
        if key.startswith("keys.") and isinstance(val, str):
            _set_item(CONFIG, key, {"configured": True,
                                    "last4": val[-4:] if val else ""})
            _set_item(CONFIG, key, {"configured": bool(val),
                                    "last4": (val[-4:] if val else "")})
        else:
            _set_item(CONFIG, key, val)
        if key == "models.llm_base_url":
            ROUTING["text_routing"]["roles"][0]["profiles"][0]["base_url"] = val
        elif key == "models.llm_model_name":
            ROUTING["text_routing"]["roles"][0]["profiles"][0]["model"] = val
    STATE["config_posts"].append(body)
    return {"updated": updated, "items": []}


def make_api_handler():
    def _handler(route):
        req = route.request
        url = req.url.split("?")[0]
        method = req.method
        if url.endswith("/api/config"):
            if method == "POST":
                try:
                    body = json.loads(req.post_data or "{}")
                except Exception:
                    body = {}
                res = _apply_config_post(body)
                route.fulfill(status=200, content_type="application/json",
                              body=json.dumps(res, ensure_ascii=False))
            else:
                route.fulfill(status=200, content_type="application/json",
                              body=json.dumps(CONFIG, ensure_ascii=False))
            return
        if url.endswith("/api/model-routing"):
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(ROUTING, ensure_ascii=False))
            return
        if url.endswith("/api/model-routing/connections") and method == "POST":
            try:
                body = json.loads(req.post_data or "{}")
            except Exception:
                body = {}
            STATE["connection_posts"].append(body)
            key = str(body.get("api_key") or "")
            conn = {
                "id": "cfast%d" % (len(CONNECTIONS) + 1),
                "name": body.get("name") or "Подключение",
                "provider": body.get("provider") or "custom",
                "base_url": body.get("base_url") or "",
                "model": body.get("model") or "",
                "purpose": body.get("purpose") or "chat",
                "has_key": bool(key),
                "key_last4": key[-4:] if key else "",
                "used_by": [],
            }
            CONNECTIONS.append(conn)
            route.fulfill(status=201, content_type="application/json",
                          body=json.dumps(ROUTING, ensure_ascii=False))
            return
        if url.endswith("/api/llm/models") and method == "POST":
            try:
                body = json.loads(req.post_data or "{}")
            except Exception:
                body = {}
            STATE["models_calls"].append(body)
            if STATE.get("models_mode") == "error":
                res = {"ok": False, "models": [],
                       "error_category": "model_access",
                       "user_message": "У этого ключа нет доступа к выбранной модели."}
            else:
                res = {"ok": True, "models": ["gpt-4o", "deepseek-chat",
                                             "qwen-max", "custom/model-x"],
                       "http_status": 200, "latency_ms": 42,
                       "checked_at": "2026-12-25T06:00:00+00:00"}
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(res, ensure_ascii=False))
            return
        if url.endswith("/api/llm/test") and method == "POST":
            try:
                body = json.loads(req.post_data or "{}")
            except Exception:
                body = {}
            STATE["llm_calls"].append(body)
            res = _probe_response(body)
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(res, ensure_ascii=False))
            return
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps(M._stub_for(url), ensure_ascii=False))
    return _handler


def serve_static(port, webroot):
    class _Handler(SimpleHTTPRequestHandler):
        def translate_path(self, path):  # noqa: N802
            p = path.split("?")[0]
            if p.startswith("/static/"):
                rel = "static/" + p[len("/static/"):]
            elif p.startswith("/web/"):
                rel = p[len("/web/"):]
            elif p in ("/", "", "/index.html"):
                rel = "index.html"
            else:
                rel = p.lstrip("/")
            return os.path.join(webroot, rel.replace("/", os.sep))

        def log_message(self, *args):
            pass
    httpd = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


CAPTURE_JS = r"""
(() => {
  const strip = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  const de = document.documentElement;
  const main = document.querySelector('main.scroll-area') || document.querySelector('main');
  const block = document.querySelector('[data-block="direct_main"]');
  const reserve = document.querySelector('[data-block="direct_fallback"]');
  const sec = block ? block.querySelector('.secret-field__input') : null;
  const saveBtn = block
    ? Array.from(block.querySelectorAll('button'))
        .find((b) => strip(b.textContent).indexOf('Сохранить') >= 0) : null;
  const testBtn = block
    ? Array.from(block.querySelectorAll('button'))
        .find((b) => strip(b.textContent).indexOf('Проверить') >= 0) : null;
  const stateBadge = (root) => {
    if (!root) return null;
    const el = root.querySelector('[data-provider-state]');
    if (!el) return null;
    return { text: strip(el.textContent), cls: el.className };
  };
  const detail = (root) => {
    if (!root) return '';
    const el = root.querySelector('[data-provider-status-detail]');
    return el ? strip(el.textContent) : '';
  };
  const roleStatus = document.querySelector('[data-model-role-check="answers"]');
  const roleDetail = document.querySelector('[data-model-role-check-detail="answers"]');
  const dirty = document.querySelector('[data-model-task-dirty], [data-role-editor-dirty], .connection-dirty');
  const bodyText = strip(document.body.innerText);
  const reveal = block ? block.querySelector('.secret-field__reveal') : null;
  const inputRect = sec ? sec.getBoundingClientRect() : null;
  const revealRect = reveal ? reveal.getBoundingClientRect() : null;
  const controls = Array.from(
    (block && block.parentElement ? block.parentElement : document)
      .querySelectorAll('button, input, select, textarea')
  ).filter((el) => {
    const r = el.getBoundingClientRect();
    return r.width > 0 || r.height > 0;
  });
  const controlIssues = [];
  controls.forEach((el) => {
    const r = el.getBoundingClientRect();
    if (r.right > window.innerWidth + 1) {
      controlIssues.push(strip(el.textContent).slice(0, 30)
        || el.getAttribute('placeholder') || el.type || el.tagName);
    }
  });
  return {
    innerWidth: window.innerWidth,
    docScrollWidth: de.scrollWidth,
    mainScrollWidth: main ? main.scrollWidth : null,
    mainClientWidth: main ? main.clientWidth : null,
    overflow: de.scrollWidth > window.innerWidth + 1,
    mainOverflow: main ? (main.scrollWidth > main.clientWidth + 1) : false,
    controlIssues: controlIssues,
    hasRawSecret: bodyText.indexOf('sk-p0-very-secret') >= 0
      || bodyText.indexOf('349c349c') >= 0,
    secretValue: sec ? sec.value : null,
    secretType: sec ? sec.type : null,
    revealVisible: !!reveal,
    revealInside: !!(inputRect && revealRect
      && revealRect.left >= inputRect.left
      && revealRect.right <= inputRect.right + 1
      && revealRect.top >= inputRect.top - 1
      && revealRect.bottom <= inputRect.bottom + 1),
    dirtyText: dirty ? strip(dirty.textContent) : '',
    saveDisabled: saveBtn ? !!saveBtn.disabled : null,
    saveText: saveBtn ? strip(saveBtn.textContent) : null,
    testText: testBtn ? strip(testBtn.textContent) : null,
    primaryState: stateBadge(block),
    primaryDetail: detail(block),
    reserveState: stateBadge(reserve),
    reserveDetail: detail(reserve),
    roleEditorState: (() => {
      const re = document.querySelector('[data-block="direct"]');
      const el = re ? re.querySelector('header [data-provider-state]') : null;
      return el ? strip(el.textContent) : '';
    })(),
    fieldLayout: (() => {
      if (!block) return {issues: [], widths: []};
      const issues = [];
      const widths = [];
      block.querySelectorAll('.prov-row').forEach((row) => {
        const lab = row.querySelector('.prov-label');
        const inp = row.querySelector('.field, .secret-field__input');
        if (!lab || !inp) return;
        const lr = lab.getBoundingClientRect();
        const ir = inp.getBoundingClientRect();
        const rr = row.getBoundingClientRect();
        widths.push(Math.round(ir.width));
        if (lr.bottom > ir.top + 3) issues.push('label-not-above:' + strip(lab.textContent));
        if (rr.width > 120 && ir.width < rr.width * 0.55) issues.push('narrow-field:' + Math.round(ir.width) + '/' + Math.round(rr.width));
      });
      return {issues: issues, widths: widths};
    })(),
    touchIssues: (() => {
      if (!block) return [];
      const out = [];
      block.querySelectorAll('button, input, select').forEach((el) => {
        const r = el.getBoundingClientRect();
        if (r.width <= 0 && r.height <= 0) return;
        if (r.height < 40) out.push((el.textContent || el.placeholder || el.tagName).trim().slice(0, 24) + ':' + Math.round(r.height));
      });
      return out;
    })(),
    modelPickerToggle: !!(block && block.querySelector('[data-model-picker-toggle]')),
    roleStatus: roleStatus ? strip(roleStatus.textContent) : '',
    roleDetail: roleDetail ? strip(roleDetail.textContent) : '',
    runtimeBanner: (() => {
      const el = document.querySelector('[data-model-runtime-reserve]');
      return el ? strip(el.textContent) : '';
    })(),
    technical: (() => {
      const el = block ? block.querySelector('[data-block-technical]') : null;
      return el ? strip(el.textContent) : '';
    })(),
    modelValue: block ? (block.querySelector('input[placeholder="Модель"]') || {}).value : null,
    baseValue: block ? (block.querySelector('input[placeholder="Адрес сервера"]') || {}).value : null,
    hasJson: bodyText.indexOf('{"error"') >= 0
      || bodyText.indexOf('{"code"') >= 0,
  };
})()
"""

failures = []
CASES = {}


def check_mobile_fields(label, c):
    lay = c.get("fieldLayout") or {}
    if lay.get("issues"):
        fail(label, "mobile field layout: %s" % lay["issues"][:5])
    if c.get("touchIssues"):
        fail(label, "touch targets < 40px: %s" % c["touchIssues"][:5])


def check_picker_desktop(page, label):
    """Open the provider model list, filter with search, select an option."""
    block = page.locator('[data-block="direct_main"]').first
    before = len(STATE["models_calls"])
    if block.locator('[data-model-picker-toggle]').count() == 0:
        fail(label, "нет кнопки выбора модели из списка")
        return
    block.locator('[data-model-picker-toggle]').click()
    page.wait_for_timeout(400)
    if len(STATE["models_calls"]) == before + 1:
        call = STATE["models_calls"][-1]
        if not call.get("draft") or call.get("base_url") != "https://old.example/v1":
            fail(label, "picker запрос не по видимому черновику: %r" % call)
        if "\u2022" in json.dumps(call, ensure_ascii=False):
            fail(label, "picker передал маску как ключ")
    else:
        fail(label, "picker не запросил /api/llm/models по нажатию")
    opts = block.locator('[data-model-picker-option]')
    if opts.count() < 4:
        fail(label, "picker не показал список моделей")
    search = block.locator('[data-model-picker-search]')
    search.fill("deep")
    page.wait_for_timeout(150)
    opts = block.locator('[data-model-picker-option]')
    texts = [opts.nth(i).inner_text().strip() for i in range(opts.count())]
    if texts != ["deepseek-chat"]:
        fail(label, "picker поиск не фильтрует: %r" % texts)
    opts.first.click()
    page.wait_for_timeout(200)
    model_val = block.locator('input[placeholder="Модель"]').input_value()
    if model_val != "deepseek-chat":
        fail(label, "picker не подставил модель: %r" % model_val)
    if len(STATE["models_calls"]) != before + 1:
        fail(label, "picker сделал лишние запросы")


def fail(label, msg):
    failures.append("%s: %s" % (label, msg))
    print("  FAIL %s: %s" % (label, msg))


def new_page(browser, width, height):
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              is_mobile=width <= 430, has_touch=width <= 430,
                              device_scale_factor=2)
    ctx.route("**/api/**", make_api_handler())
    ctx.route(re.compile(r".*/static/vendor/telegram-web-app\.js(\?.*)?$"),
              lambda route: route.fulfill(
                  status=200, content_type="application/javascript",
                  body=SDK_STUB))
    page = ctx.new_page()
    page.set_default_timeout(15000)
    errors = []
    page.on("console",
            lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    return ctx, page, errors


def open_answers(browser, width, height, label):
    ctx, page, errors = new_page(browser, width, height)
    page.goto(BASE + "/#/ai/llm", wait_until="load")
    page.wait_for_timeout(1500)
    btn = page.locator('[data-model-role-settings="answers"]').first
    if btn.count() == 0:
        fail(label, "нет кнопки «Настроить» основной модели")
        return ctx, page, errors
    btn.click()
    page.wait_for_timeout(700)
    return ctx, page, errors


def cap(page):
    return page.evaluate(CAPTURE_JS)


def check_layout(label, c):
    if c["overflow"]:
        fail(label, "горизонтальная прокрутка: scrollWidth %d > %d"
             % (c["docScrollWidth"], c["innerWidth"]))
    if c["mainOverflow"]:
        fail(label, "main overflow: %s > %s"
             % (c["mainScrollWidth"], c["mainClientWidth"]))
    if c["controlIssues"]:
        fail(label, "элементы вне viewport: %s" % c["controlIssues"][:5])
    if c["hasRawSecret"]:
        fail(label, "raw secret в DOM")
    if c["hasJson"]:
        fail(label, "сырой JSON в интерфейсе")


def run_desktop(browser, shots=None):
    global CONFIG, ROUTING
    label = "desktop"
    # Очистка состояния от предыдущих прогонов.
    _set_item(CONFIG, "models.llm_base_url", "https://old.example/v1")
    _set_item(CONFIG, "models.llm_model_name", "old-model")
    _set_item(CONFIG, "keys.llm_api_key",
              {"configured": True, "last4": OLD_LAST4})
    ROUTING["runtime"] = {"active": "", "active_reserve": False}
    STATE["probe"] = "ok"
    STATE["models_mode"] = "ok"
    STATE["llm_calls"].clear()
    STATE["models_calls"].clear()
    STATE["config_posts"].clear()
    STATE["connection_posts"].clear()

    ctx, page, errors = open_answers(browser, 1280, 900, label)
    try:
        c0 = cap(page)
        check_layout(label, c0)
        if c0["secretValue"] != "\u2022" * 8 + OLD_LAST4:
            fail(label, "маска не внутри поля: %r" % c0["secretValue"])
        if c0["secretType"] != "text":
            fail(label, "маска должна быть type=text: %r" % c0["secretType"])
        if c0["revealVisible"]:
            fail(label, "глаз виден для сохранённого секрета")
        if c0["saveDisabled"] is not True:
            fail(label, "«Сохранить» активна без изменений")
        if c0["dirtyText"]:
            fail(label, "индикатор изменений виден без правок: %r"
                 % c0["dirtyText"])
        CASES[label + "-initial"] = c0
        if STATE["models_calls"]:
            fail(label, "список моделей запрошен при открытии формы")
        # Без изменений «Проверить» проверяет сохранённое подключение
        # (draft=false, сервер сам резолвит сохранённый ключ).
        page.locator('[data-block="direct_main"] button:has-text("Проверить")').click()
        page.wait_for_timeout(450)
        if not STATE["llm_calls"]:
            fail(label, "проверка без изменений не вызвала /api/llm/test")
        else:
            saved_call = STATE["llm_calls"][-1]
            if saved_call.get("draft"):
                fail(label, "без изменений проверка помечена draft=true")
            if saved_call.get("base_url") or saved_call.get("model") or saved_call.get("api_key"):
                fail(label, "без изменений переданы поля вместо сохранённого: %r"
                     % saved_call)
        if "Доступна" not in cap(page)["primaryState"]["text"]:
            fail(label, "проверка сохранённого подключения не показала статус")
        check_picker_desktop(page, label)

        # 3) правка адреса/модели/ключа + проверка черновика без сохранения.
        page.fill('[data-block="direct_main"] input[placeholder="Адрес сервера"]',
                  "https://new.example/v1")
        page.fill('[data-block="direct_main"] input[placeholder="Модель"]',
                  "new-model")
        sec = page.locator('[data-block="direct_main"] .secret-field__input').first
        sec.focus()
        sec.fill(SECRET_SENTINEL)
        page.wait_for_timeout(250)
        c1 = cap(page)
        check_layout(label + "-edited", c1)
        if c1["secretValue"] != SECRET_SENTINEL:
            fail(label, "новый ввод не заменил маску: %r" % c1["secretValue"])
        if c1["secretType"] != "password":
            fail(label, "новый ключ должен быть скрыт: %r" % c1["secretType"])
        if not c1["revealVisible"]:
            fail(label, "глаз не появился для нового ввода")
        if not c1["revealInside"]:
            fail(label, "глаз вне поля")
        if "Есть несохраненные изменения" not in c1["dirtyText"]:
            fail(label, "нет индикатора «Есть несохраненные изменения»: %r"
                 % c1["dirtyText"])
        if c1["saveDisabled"] is not False:
            fail(label, "«Сохранить» неактивна при изменениях")
        # глаз показывает новый ключ
        page.locator('[data-block="direct_main"] .secret-field__reveal').click()
        page.wait_for_timeout(120)
        c1b = cap(page)
        if c1b["secretType"] != "text":
            fail(label, "глаз не раскрыл новый ключ")
        page.locator('[data-block="direct_main"] .secret-field__reveal').click()
        page.wait_for_timeout(100)

        # Проверить → уходит draft=true с видимыми полями, без сохранения.
        STATE["probe"] = "ok"
        page.locator('[data-block="direct_main"] button:has-text("Проверить")').click()
        page.wait_for_timeout(500)
        if not STATE["llm_calls"]:
            fail(label, "«Проверить» не вызвала /api/llm/test")
        else:
            call = STATE["llm_calls"][-1]
            if not call.get("draft"):
                fail(label, "проверка не помечена draft=true: %r" % call)
            if call.get("base_url") != "https://new.example/v1":
                fail(label, "проверка взяла не видимый base_url: %r" % call)
            if call.get("model") != "new-model":
                fail(label, "проверка взяла не видимую модель: %r" % call)
            if call.get("api_key") != SECRET_SENTINEL:
                fail(label, "проверка не взяла видимый новый ключ")
            if "\u2022" in json.dumps(call, ensure_ascii=False):
                fail(label, "маска ушла в проверку как ключ")
        if STATE["config_posts"]:
            fail(label, "проверка черновика изменила конфигурацию")
        c2 = cap(page)
        if "Доступна" not in c2["primaryState"]["text"]:
            fail(label, "статус проверки: %r" % c2["primaryState"])
        if "128" not in (c2["primaryDetail"] or ""):
            fail(label, "в статусе нет задержки: %r" % c2["primaryDetail"])
        CASES[label + "-tested"] = c2

        # 4) Сохранить → ОДИН пакет (адрес+модель+ключ), маска обновилась.
        page.locator('[data-block="direct_main"] button:has-text("Сохранить")').click()
        page.wait_for_timeout(900)
        if len(STATE["config_posts"]) != 1:
            fail(label, "ожидался 1 атомарный POST конфигурации, было %d"
                 % len(STATE["config_posts"]))
        else:
            items = {i["key"]: i["value"]
                     for i in (STATE["config_posts"][0].get("items") or [])}
            if items.get("models.llm_base_url") != "https://new.example/v1":
                fail(label, "адрес не в пакете: %r" % items)
            if items.get("models.llm_model_name") != "new-model":
                fail(label, "модель не в пакете: %r" % items)
            if items.get("keys.llm_api_key") != SECRET_SENTINEL:
                fail(label, "ключ не в том же пакете (не атомарно)")
        c3 = cap(page)
        check_layout(label + "-saved", c3)
        if c3["secretValue"] != "\u2022" * 8 + NEW_LAST4:
            fail(label, "после сохранения нет новой маски: %r"
                 % c3["secretValue"])
        if c3["hasRawSecret"]:
            fail(label, "новый ключ остался в DOM после сохранения")
        if "Доступна" not in (c3["roleEditorState"] or ""):
            fail(label, "заголовок роли после сохранения: %r"
                 % c3["roleEditorState"])
        CASES[label + "-saved"] = c3
        if shots:
            page.screenshot(path=os.path.join(shots, label + "-saved.png"))

        # reload — секрет не возвращается браузеру, маска сохранена.
        page.reload(wait_until="load")
        page.wait_for_timeout(1500)
        page.locator('[data-model-role-settings="answers"]').first.click()
        page.wait_for_timeout(600)
        c4 = cap(page)
        if c4["secretValue"] != "\u2022" * 8 + NEW_LAST4:
            fail(label, "после reload маска не восстановлена: %r"
                 % c4["secretValue"])
        if c4["hasRawSecret"]:
            fail(label, "raw secret после reload")
        CASES[label + "-reloaded"] = c4

        # 5) Отмена сбрасывает черновик и не сохраняет.
        before_posts = len(STATE["config_posts"])
        page.fill('[data-block="direct_main"] input[placeholder="Модель"]',
                  "temp-unsaved")
        page.wait_for_timeout(200)
        cancel = page.locator('[data-role-editor-close]').first
        if cancel.count() == 0:
            fail(label, "нет кнопки «Отмена»")
        else:
            cancel.click()
            page.wait_for_timeout(300)
        page.locator('[data-model-role-settings="answers"]').first.click()
        page.wait_for_timeout(500)
        c5 = cap(page)
        if c5["modelValue"] != "new-model":
            fail(label, "отмена не вернула сохранённую модель: %r"
                 % c5["modelValue"])
        if c5["secretValue"] != "\u2022" * 8 + NEW_LAST4:
            fail(label, "отмена потеряла маску: %r" % c5["secretValue"])
        if len(STATE["config_posts"]) != before_posts:
            fail(label, "отмена отправила сохранение")
        CASES[label + "-cancelled"] = c5

        # 6) различимые ошибки (auth/balance/rate/timeout).
        for mode, want_status, want_detail, tech_key in (
                ("auth", "Ошибка авторизации", "отклонил API-ключ",
                 "req-auth-1"),
                ("balance", "Недостаточно средств", "недостаточно средств",
                 "req-bal-1"),
                ("rate", "Превышен лимит", "30 секунд", "req-rate-1"),
                ("timeout", "Временно недоступна", "Повторите попытку позже",
                 "req-503-1")):
            STATE["probe"] = mode
            page.locator('[data-block="direct_main"] button:has-text("Проверить")').click()
            page.wait_for_timeout(450)
            cm = cap(page)
            if want_status not in cm["primaryState"]["text"]:
                fail(label, "ошибка %s: статус %r, ожидалось %r"
                     % (mode, cm["primaryState"]["text"], want_status))
            if want_detail not in (cm["primaryDetail"] or ""):
                fail(label, "ошибка %s: деталь %r" % (mode, cm["primaryDetail"]))
            if tech_key not in (cm["technical"] or ""):
                fail(label, "ошибка %s: нет раскрываемых техдеталей: %r"
                     % (mode, cm["technical"]))
            if cm["hasJson"]:
                fail(label, "ошибка %s: сырой JSON в UI" % mode)
            check_layout(label + "-err-" + mode, cm)
        CASES[label + "-errors"] = cap(page)
        if errors:
            fail(label, "console_errors=%r" % errors[:3])
    finally:
        ctx.close()

    # 7) Основная недоступна, резерв работает.
    ROUTING["runtime"] = {
        "active": "reserve", "active_reserve": True,
        "model": "reserve-model", "provider": "reserve.example",
        "primary_model": "new-model", "primary_provider": "new.example",
        "reserve_model": "reserve-model",
        "reserve_provider": "reserve.example",
        "reason_category": "rate_limit",
        "reason_message":
            "Превышен лимит запросов. Повторите попытку через 30 секунд.",
        "at": 1798000000.0, "source": "runtime_call",
    }
    ctx, page, errors = open_answers(browser, 1280, 900, label)
    try:
        page.wait_for_timeout(500)
        cr = cap(page)
        check_layout(label + "-reserve", cr)
        if "Работает резерв" not in cr["roleStatus"]:
            fail(label, "роль не показывает «Работает резерв»: %r"
                 % cr["roleStatus"])
        if "reserve-model" not in (cr["roleDetail"] or ""):
            fail(label, "роль не показывает резервную модель: %r"
                 % cr["roleDetail"])
        if "reserve-model" not in (cr["runtimeBanner"] or ""):
            fail(label, "нет баннера резерва в разделе текстовых моделей")
        if "Работает резерв" not in cr["reserveState"]["text"]:
            fail(label, "карточка резерва: %r" % cr["reserveState"])
        if "reserve-model" not in (cr["reserveDetail"] or ""):
            fail(label, "деталь резерва без модели: %r" % cr["reserveDetail"])
        if "Превышен лимит" not in cr["primaryState"]["text"]:
            fail(label, "основная карточка при резерве: %r"
                 % cr["primaryState"])
        if "30 секунд" not in (cr["primaryDetail"] or ""):
            fail(label, "причина недоступности основной не показана: %r"
                 % cr["primaryDetail"])
        CASES[label + "-reserve"] = cr
        if shots:
            page.screenshot(path=os.path.join(shots, label + "-reserve.png"))
        if errors:
            fail(label + "-reserve", "console_errors=%r" % errors[:3])
    finally:
        ctx.close()

    # 8) произвольное подключение: свой провайдер/URL/модель/ключ.
    ROUTING["runtime"] = {"active": "", "active_reserve": False}
    ctx, page, errors = open_answers(browser, 1280, 900, label)
    try:
        create = page.locator('[data-model-connection-create]').first
        if create.count() == 0:
            fail(label, "нет кнопки нового подключения")
        else:
            create.click()
            page.wait_for_timeout(300)
            page.fill('[data-model-connection-name]', "Свой провайдер")
            page.fill('[data-model-connection-provider]', "custom-provider")
            page.fill('[data-model-connection-base-url]',
                      "https://custom.example/v1")
            page.fill('[data-model-connection-model]', "custom/model-1")
            mp_toggle = page.locator('[data-model-connection-editor] [data-model-picker-toggle]').first
            if mp_toggle.count() == 0:
                fail(label, "нет выбора модели в подключении")
            else:
                before_m = len(STATE["models_calls"])
                mp_toggle.click()
                page.wait_for_timeout(350)
                if len(STATE["models_calls"]) != before_m + 1:
                    fail(label, "подключение: список моделей не запрошен")
                else:
                    mcall = STATE["models_calls"][-1]
                    if (not mcall.get("draft")
                            or mcall.get("base_url") != "https://custom.example/v1"):
                        fail(label, "подключение: picker не по черновику: %r" % mcall)
                opts = page.locator('[data-model-connection-editor] [data-model-picker-option]')
                if opts.count():
                    opts.filter(has_text="custom/model-x").first.click()
                    page.wait_for_timeout(200)
                    if (page.locator('[data-model-connection-model]').input_value()
                            != "custom/model-x"):
                        fail(label, "подключение: picker не подставил модель")
            sec = page.locator('[data-model-connection-editor] .secret-field__input').first
            if sec.count() == 0:
                sec = page.locator('.model-connection-modal .secret-field__input').first
            sec.focus()
            sec.fill("sk-custom-key-1234")
            page.wait_for_timeout(200)
            if sec.get_attribute("type") != "password":
                fail(label, "ключ подключения не скрыт")
            page.locator('[data-model-connection-save]').click()
            page.wait_for_timeout(600)
            if not STATE["connection_posts"]:
                fail(label, "создание подключения не отправило POST")
            else:
                body = STATE["connection_posts"][-1]
                if body.get("provider") != "custom-provider":
                    fail(label, "произвольный провайдер не сохранён: %r" % body)
                if body.get("api_key") != "sk-custom-key-1234":
                    fail(label, "ключ подключения не сохранён в POST")
            if "sk-custom-key-1234" in page.content():
                fail(label, "raw ключ подключения в DOM")
            CASES[label + "-connection"] = cap(page)
        if errors:
            fail(label + "-connection", "console_errors=%r" % errors[:3])
    finally:
        ctx.close()


def run_mobile(browser, shots=None):
    for width, height in ((320, 640), (360, 740), (390, 844)):
        label = "mobile-%dx%d" % (width, height)
        _set_item(CONFIG, "models.llm_base_url", "https://old.example/v1")
        _set_item(CONFIG, "models.llm_model_name", "old-model")
        _set_item(CONFIG, "keys.llm_api_key",
                  {"configured": True, "last4": OLD_LAST4})
        ROUTING["runtime"] = {"active": "", "active_reserve": False}
        ctx, page, errors = open_answers(browser, width, height, label)
        try:
            c = cap(page)
            check_layout(label, c)
            check_mobile_fields(label, c)
            if c["secretValue"] != "\u2022" * 8 + OLD_LAST4:
                fail(label, "маска не показана: %r" % c["secretValue"])
            if not c["revealInside"] and c["revealVisible"]:
                fail(label, "глаз вне поля")
            # Правка + проверка на узком экране.
            page.fill('[data-block="direct_main"] input[placeholder="Модель"]',
                      "mobile-model")
            STATE["probe"] = "ok"
            page.locator('[data-block="direct_main"] button:has-text("Проверить")').click()
            page.wait_for_timeout(450)
            cm = cap(page)
            check_layout(label + "-edited", cm)
            check_mobile_fields(label + "-edited", cm)
            if "Доступна" not in cm["primaryState"]["text"]:
                fail(label, "проверка на mobile: %r" % cm["primaryState"])
            CASES[label] = cm
            if shots:
                page.screenshot(path=os.path.join(shots, label + ".png"))
            # Мобильная форма произвольного подключения: одна колонка,
            # поля во всю ширину, без overflow; скриншот для ревью.
            create = page.locator('[data-model-connection-create]').first
            if create.count():
                create.scroll_into_view_if_needed()
                create.click()
                page.wait_for_timeout(300)
                conn_c = page.evaluate("""() => {
                  const de = document.documentElement;
                  const modal = document.querySelector('.model-connection-modal');
                  const panel = modal ? modal.querySelector('[role="dialog"]') : null;
                  const issues = [];
                  if (panel) {
                    panel.querySelectorAll('.model-task-drawer__field').forEach((f) => {
                      const inp = f.querySelector(
                        'input:not(.nc-native-select-hidden), ' +
                        'select:not(.nc-native-select-hidden), ' +
                        'textarea, .secret-field__input');
                      if (!inp) return;
                      const fr = f.getBoundingClientRect();
                      const ir = inp.getBoundingClientRect();
                      if (ir.width < fr.width * 0.8) issues.push(Math.round(ir.width) + '/' + Math.round(fr.width));
                      if (ir.right > window.innerWidth + 1) issues.push('offscreen');
                    });
                  }
                  return {overflow: de.scrollWidth > window.innerWidth + 1,
                          issues: issues};
                }""")
                if conn_c["overflow"]:
                    fail(label + "-connection", "горизонтальная прокрутка модалки")
                if conn_c["issues"]:
                    fail(label + "-connection",
                         "поля подключения уже колонки: %r" % conn_c["issues"])
                CASES[label + "-connection"] = conn_c
                if shots:
                    page.screenshot(path=os.path.join(shots, label + "-connection.png"))
                page.locator('[data-model-connection-cancel]').click()
                page.wait_for_timeout(150)
            if errors:
                fail(label, "console_errors=%r" % errors[:3])
        finally:
            ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--webroot", default=os.path.join(REPO, "web"))
    ap.add_argument("--shots", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--port", type=int, default=PORT)
    args = ap.parse_args()
    global BASE
    BASE = "http://127.0.0.1:%d" % args.port
    serve_static(args.port, os.path.abspath(args.webroot))
    if args.shots:
        os.makedirs(args.shots, exist_ok=True)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        exe = (os.environ.get("P0_CHROMIUM")
               or ("/usr/bin/chromium" if os.path.exists("/usr/bin/chromium")
                   else None))
        browser = (p.chromium.launch(executable_path=exe) if exe
                   else p.chromium.launch())
        with browser:
            run_desktop(browser, shots=args.shots or None)
            run_mobile(browser, shots=args.shots or None)
    report = {"failures": failures, "cases": CASES}
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    print("[p0-model-ui] failures =", len(failures))
    for f in failures:
        print("  -", f)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
