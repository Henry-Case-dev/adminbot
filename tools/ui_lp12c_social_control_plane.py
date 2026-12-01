"""LP-12-C (EPIC-LIVING-PERSONALITY §12.6) — Playwright-харнесс вкладки
«Социальные источники» (additive tab внутри раздела «Поиск»).

Реальный `web/index.html` + `web/static/*` на локальном http-сервере;
`/api/*` перехватываются Playwright'ом и отдаются ДЕТЕРМИНИРОВАННЫМИ
fixtures (без сети, БД и секретов). Проверяются состояния:

  * `ready`   — публичные источники включены, Двач готов, у остальных адаптера
                 нет; «Проверить» реально выполняется (stub-операции) и
                 результат честно рендерится; управление досками работает;
  * `off`     — мастер/секция выключены: честные «выключено», а не «работает»;
  * `failing` — провайдер временно недоступен: честный статус, без подмены
                 «ключ сохранён = работает».

Десктоп и мобайл: скриншоты в
`plans/features/epic-living-personality/evidence/lp-12-c/`.
Не заменяет независимую Browser Use-проверку (она будет на этом харнессе).

Запуск: py -3 tools/ui_lp12c_social_control_plane.py
"""
import copy
import json
import os
import sys
import threading
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ui_round1025_matrix as M  # noqa: E402

REPO = M.REPO
PORT = M.PORT + 71
OUT = os.path.join(REPO, "plans", "features", "epic-living-personality",
                   "evidence", "lp-12-c")
RAW = os.path.join(REPO, "tools", "_ui_lp12c_social.json")
CHAT = -1001234567890

TITLES = {
    "x": "X / Twitter", "reddit": "Reddit", "hn": "Hacker News",
    "youtube": "YouTube", "linkedin": "LinkedIn",
    "instagram": "Instagram", "appstore": "App Store",
    "dvach": "Двач (2ch)",
}


def _platform(pid, status, reason="", operation_state=None):
    if pid == "dvach":
        ops = [
            {"operation": "browse", "state": operation_state or "ready",
             "reason": reason if status != "ready" else ""},
            {"operation": "read", "state": operation_state or "ready",
             "reason": reason if status != "ready" else ""},
            {"operation": "search", "state": "unsupported",
             "reason": "no_native_search"},
            {"operation": "archive", "state": "unsupported",
             "reason": "no_native_archive"},
        ]
    else:
        ops = [{"operation": op, "state": "unsupported",
                "reason": "no_backend"}
               for op in ("browse", "read", "search", "archive")]
    return {"id": pid, "title": TITLES[pid], "status": status,
            "reason_code": reason, "detail": "",
            "tryable": status == "ready", "operations": ops}


def _status_stub(state):
    if state == "off":
        platforms = [_platform("x", "unsupported", "no_backend"),
                     _platform("reddit", "unsupported", "no_backend"),
                     _platform("hn", "unsupported", "no_backend"),
                     _platform("youtube", "unsupported", "no_backend"),
                     _platform("linkedin", "unsupported", "no_backend"),
                     _platform("instagram", "unsupported", "no_backend"),
                     _platform("appstore", "unsupported", "no_backend"),
                     _platform("dvach", "disabled", "section_disabled",
                               operation_state="disabled")]
        return {"ok": True, "chat_id": CHAT, "checked_at":
                "2026-12-01T00:00:00+00:00", "master": True,
                "section": False,
                "effective": {"status": "disabled",
                              "reason_code": "section_disabled",
                              "detail": "social_sources_off",
                              "source": "runtime"},
                "platforms": platforms,
                "dvach_boards": {"boards": [], "count": 0,
                                  "all_boards_allowed": True},
                "outcomes": [], "probe_available": True}
    dvach_status = "temporarily_unavailable" if state == "failing" else "ready"
    reason = "provider_unavailable" if state == "failing" else ""
    dvach_state = ("temporarily_unavailable" if state == "failing"
                   else "ready")
    platforms = [_platform(pid, "unsupported", "no_backend")
                 for pid in ("x", "reddit", "hn", "youtube", "linkedin",
                             "instagram", "appstore")]
    platforms.append(_platform("dvach", dvach_status, reason,
                               operation_state=dvach_state))
    outcomes = [{
        "ts": 1796100000, "event_name": "social_source_outcome",
        "outcome": "success", "status": "ok", "reason_code": "",
        "duration_ms": 412, "trace_id": "turn-demo-1",
    }, {
        "ts": 1796099000, "event_name": "social_source_outcome",
        "outcome": "failed", "status": "error",
        "reason_code": "provider_unavailable", "duration_ms": 30012,
        "trace_id": "turn-demo-2",
    }]
    if state == "failing":
        outcomes = outcomes[1:]
    return {
        "ok": True, "chat_id": CHAT, "checked_at": "2026-12-01T00:00:00+00:00",
        "master": True, "section": True,
        "effective": {"status": dvach_status, "reason_code": reason,
                      "detail": "adapter_ready" if state == "ready" else
                                "provider_unavailable",
                      "source": "outcome" if state == "failing" else "runtime"},
        "platforms": platforms,
        "dvach_boards": {
            "boards": ["ai", "pr"] if state != "off" else [],
            "count": 2 if state != "off" else 0,
            "all_boards_allowed": state == "off",
        },
        "outcomes": outcomes, "probe_available": True,
    }


BOARDS = [
    {"id": "b", "title": "Бред", "category": "Разное", "description": ""},
    {"id": "ai", "title": "Искусственный интеллект", "category": "Тематика",
     "description": ""},
    {"id": "pr", "title": "Программирование", "category": "Тематика",
     "description": ""},
    {"id": "tech", "title": "Технологии", "category": "Тематика",
     "description": ""},
]


def _boards_stub(state):
    allowed = ["ai", "pr"] if state != "off" else []
    boards = []
    for b in BOARDS:
        row = dict(b)
        row["allowed"] = (not allowed) or b["id"] in allowed
        boards.append(row)
    return {"ok": True, "checked_at": "2026-12-01T00:00:00+00:00",
            "count": len(boards), "boards": boards,
            "allowed": allowed, "all_boards_allowed": not allowed}


def _probe_stub():
    return {
        "ok": True, "platform": "dvach",
        "checked_at": "2026-12-01T00:00:00+00:00", "latency_ms": 640,
        "status": "ok",
        "operations": [
            {"operation": "boards", "status": "ok", "count": 158},
            {"operation": "browse", "status": "ok", "count": 30,
             "board": "ai"},
            {"operation": "read", "status": "ok", "count": 12,
             "board": "ai", "thread": "123456"},
            {"operation": "search", "status": "unsupported",
             "reason": "no_native_search"},
            {"operation": "archive", "status": "unsupported",
             "reason": "no_native_archive"},
        ],
    }


def _config_stub(state):
    data = copy.deepcopy(M.CONFIG_STUB)
    # WS_MODULES (навигация) строится из `modules` DTO реального реестра —
    # без него deep-link `#/modules/search/social` уходил бы в «Модуль не
    # найден». DTO источник один, статического списка в JS нет.
    try:
        from services.module_registry import registry_for_frontend
        data["modules"] = registry_for_frontend()
    except Exception:          # pragma: no cover - харнесс остаётся живым
        data.setdefault("modules", [])
    on = state != "off"
    for item in data.get("items", []):
        if item.get("key") == "flags.social_sources_enabled":
            item["value"] = on
            item["global_value"] = on
        elif item.get("key") == "flags.social_source_dvach_enabled":
            item["value"] = on
            item["global_value"] = on
    return data


def _api_stub(state, method, path, body):
    if path.startswith("/api/config"):
        return _config_stub(state)
    if path.endswith("/api/search/social"):
        return _status_stub(state)
    if path.endswith("/api/search/social/boards"):
        return _boards_stub(state)
    if path.endswith("/api/search/social/probe"):
        return _probe_stub()
    if path.endswith("/api/search/social/dvach/boards"):
        ids = []
        if isinstance(body, dict):
            ids = [str(x) for x in (body.get("boards") or [])]
        return {"ok": True, "boards": ids, "rejected": [],
                "all_boards_allowed": not ids}
    return M._stub_for(path)


def _run():
    from playwright.sync_api import sync_playwright

    os.makedirs(OUT, exist_ok=True)
    os.chdir(REPO)
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), M._Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    result = {"failures": [], "console_errors": [], "console": [],
              "states": {}, "screenshots": []}
    url = "http://127.0.0.1:%d/web/index.html" % PORT
    viewports = (("desktop", {"width": 1280, "height": 900}, False),
                 ("mobile", {"width": 390, "height": 844}, True))
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for state in ("ready", "off", "failing"):
                result["states"][state] = {}
                for label, vp, mobile in viewports:
                    ctx = browser.new_context(viewport=vp, is_mobile=mobile,
                                              has_touch=mobile)
                    ctx.add_init_script(M.TMA_STUB)

                    def _handler(route, *args, state=state):
                        req = route.request
                        from urllib.parse import urlsplit
                        path = urlsplit(req.url).path
                        body = None
                        try:
                            if req.post_data:
                                body = json.loads(req.post_data)
                        except Exception:
                            body = None
                        payload = _api_stub(state, req.method, path, body)
                        route.fulfill(status=200,
                                      content_type="application/json",
                                      body=json.dumps(payload))

                    ctx.route("**/api/**", _handler)
                    page = ctx.new_page()
                    tag = "%s-%s" % (state, label)
                    page.on("console", lambda m, T=tag: (
                        result["console"].append("%s %s: %s"
                                                 % (T, m.type, m.text[:300])),
                        result["console_errors"].append(
                            "%s: %s" % (T, m.text[:200]))
                        if m.type == "error" else None))
                    page.on("pageerror", lambda e, T=tag: result[
                        "console_errors"].append("%s pageerror: %s"
                                                 % (T, str(e)[:200])))
                    page.on("dialog", lambda d: d.accept())
                    page.goto(url + "#/modules/search/social",
                              wait_until="load")
                    try:
                        page.wait_for_selector("[data-social-control-plane]",
                                               timeout=15000)
                    except Exception:
                        try:
                            vm = page.evaluate("""() => {
                              const v = window.__adminbotVm || {};
                              return {configError: v.configError,
                                configStatus: v.configErrorStatus,
                                items: (v.configItems||[]).length,
                                modules: (v.modules||[]).length,
                                f3: v._f3RegistryApplied,
                                route: v.route, activeTab: v.activeTab,
                                workspace: v.workspace ? {
                                  slug: v.workspace.slug,
                                  tab: v.workspace.tab} : null,
                                hash: window.location.hash};
                            }""")
                        except Exception as exc:
                            vm = {"evalError": str(exc)}
                        print(json.dumps({
                            "url": page.url,
                            "vm": vm,
                            "body": page.inner_text("body")[:1500],
                            "console": result["console"][-20:],
                        }, ensure_ascii=False, indent=2))
                        raise
                    page.wait_for_timeout(600)
                    probe = page.evaluate(
                        """() => {
                        const q = (s) => document.querySelector(s);
                        const cards = Array.from(
                          document.querySelectorAll('[data-social-card]'));
                        const dv = q('[data-social-card="dvach"]');
                        return {
                          cards: cards.map(c => c.getAttribute('data-social-card')),
                          dvachStatus: dv ? (dv.querySelector('[data-social-status]')||{}).textContent.trim() : null,
                          hasProbe: !!q('[data-social-probe="dvach"]'),
                          hasBoards: !!q('[data-social-boards]'),
                          hasOutcomes: !!q('[data-social-outcomes]'),
                          effective: (q('[data-social-effective]')||{}).textContent.trim() || '',
                          sectionToggle: !!q('[data-social-section-toggle]'),
                          bodyText: (document.body.innerText || ''),
                          scrollWidth: document.documentElement.scrollWidth,
                          innerWidth: window.innerWidth,
                        };
                        }""")
                    checks = result["states"][state].setdefault(label, {})
                    checks.update(probe)
                    fails = result["failures"]
                    if len(probe["cards"]) != 8:
                        fails.append("%s: ожидалось 8 карточек, есть %d"
                                     % (tag, len(probe["cards"])))
                    if not probe["hasProbe"]:
                        fails.append("%s: нет кнопки «Проверить»" % tag)
                    if not probe["hasBoards"]:
                        fails.append("%s: нет блока досок" % tag)
                    if probe["scrollWidth"] > probe["innerWidth"] + 1:
                        fails.append("%s: горизонтальный скролл" % tag)
                    if state == "ready":
                        if probe["dvachStatus"] != "готово":
                            fails.append("%s: Двач не «готово»: %r"
                                         % (tag, probe["dvachStatus"]))
                        if not probe["hasOutcomes"]:
                            fails.append("%s: нет блока исходов" % tag)
                    if state == "off":
                        if "выключено" not in probe["bodyText"]:
                            fails.append("%s: нет честного «выключено»" % tag)
                    if state == "failing":
                        if "временно недоступно" not in probe["bodyText"]:
                            fails.append("%s: нет «временно недоступно»" % tag)

                    if state == "ready" and label == "desktop":
                        page.click('[data-social-probe="dvach"]')
                        page.wait_for_selector("[data-social-probe-result]",
                                               timeout=15000)
                        probe_text = page.inner_text(
                            "[data-social-probe-result]")
                        checks["probeText"] = probe_text
                        if "каталог досок" not in probe_text:
                            fails.append("%s: проба не показала операции"
                                         % tag)
                        if "нет нативного поиска" not in probe_text:
                            fails.append("%s: проба не показала unsupported"
                                         % tag)

                    # Скриншот — до интерактивного сохранения (без toast);
                    # внутренний scroll-area возвращаем к началу.
                    page.evaluate("""() => {
                      const sc = document.querySelector('main.scroll-area');
                      if (sc) sc.scrollTop = 0;
                      window.scrollTo(0, 0);
                    }""")
                    page.wait_for_timeout(250)
                    shot = os.path.join(OUT, "social-%s.png" % tag)
                    page.screenshot(path=shot, full_page=True)
                    result["screenshots"].append(
                        os.path.relpath(shot, REPO).replace(os.sep, "/"))

                    if state == "ready" and label == "desktop":
                        # Управление досками: снять доску → сохранить
                        # (проверяем путь записи; скриншот уже снят).
                        page.click('[data-social-board-row="ai"] input')
                        page.wait_for_timeout(100)
                        page.click("[data-social-save-boards]")
                        page.wait_for_timeout(500)
                        checks["boardsAfterSave"] = page.inner_text(
                            "[data-social-boards-summary]")
                    ctx.close()
            browser.close()
    finally:
        httpd.shutdown()
    result["ok"] = not result["failures"] and not result["console_errors"]
    with open(RAW, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"ok": result["ok"],
                      "failures": result["failures"],
                      "console_errors": result["console_errors"],
                      "screenshots": result["screenshots"]},
                     ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(_run())
