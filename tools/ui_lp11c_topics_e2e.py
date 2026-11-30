"""LP-11-C — Playwright/Chromium Browser-Verification «Темы и память».

Проверяются измеримые DOM-контракты на РЕАЛЬНЫХ web/index.html / app.js /
app.css (статика + route-стабы API; прецеденты ui_mca12_stories_e2e,
ui_round1025_matrix). Это НЕ production acceptance и НЕ замена независимому
Browser Use прогону: тот выполняется отдельно.

Состояния (детерминированные, задаются fixture-payload'ами одного handler'а):

  * empty            — тем нет: честное «ещё не зарегистрированы», не ноль;
  * unknown_period   — запрошен период без корпуса: «неизвестно», не ноль;
  * partial_coverage — покрытие частичное + пауза/возврат темы;
  * multi_topic      — 4 темы, серии, общая тема с 0 связей (unknown ≠ 0),
                       карточка темы с back-links на эпизод/историю.

Viewports: desktop 1280×800 (все состояния), mobile 390×844 (partial +
multi), reduced-motion. Проверяется: отсутствие горизонтального overflow,
наличие данных, честные unknown/partial тексты, раскрытие карточки темы
БЕЗ смены маршрута, переход по back-link открывает существующую карточку
эпизода (прецедентный компонент), мобильная вёрстка.

Запуск: <venv>\\Scripts\\python tools\\ui_lp11c_topics_e2e.py
Артефакты: tools/_ui_lp11c_topics_e2e.json, tools/_ui_lp11c_*.png
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ui_round1025_matrix as M  # noqa: E402  (сервер/TMA-стаб — reuse)

def _start_server():
    """Свой ephemeral-порт: не переиспользуем общий 8791 (на машине могут
    висеть чужие harness-серверы; SO_REUSEADDR на Windows молча отдаёт
    запросы чужому listener'у)."""
    import threading
    from http.server import ThreadingHTTPServer
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), M._Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]
RAW = os.path.join(M.REPO, "tools", "_ui_lp11c_topics_e2e.json")
SHOT_DIR = os.path.join(M.REPO, "tools")

CHAT_ID = -1001234567890
NOW = 1790000000


def _ts(y, mo, d):
    import datetime
    return int(datetime.datetime(y, mo, d, tzinfo=datetime.timezone.utc)
               .timestamp())


def _metric(unit, value, status="ok", coverage="complete"):
    return {
        "metric_id": "tp:000000000000",
        "status": status,
        "value": value,
        "unit": unit,
        "query_spec_hash": "000000000000",
        "human_label": unit,
        "scope": {"chat_id": CHAT_ID, "topic_key": None, "period": "all"},
        "coverage": coverage,
        "time_bounds": {"from_ts": _ts(2022, 1, 1), "to_ts": _ts(2024, 12, 1)},
        "data_as_of": _ts(2024, 12, 1),
        "watermark": {"max_timestamp": _ts(2024, 12, 1)},
        "reason": None,
        "metric": unit,
        "method": "topic_registry_sql_v1",
        "method_label": "topic_registry_sql_v1",
    }


def _series(rows):
    return [{"period": period, "episodes": ep, "messages": ms}
            for period, ep, ms in rows]


def _topic(topic_id, key, name, counts, series, coverage, *, first, last,
           burst=None, gaps=None, returns=None):
    return {
        "topic_id": topic_id, "topic_key": key, "name": name,
        "description": "", "state": "active", "merged_into": None,
        "revision": 1, "first_ts": first, "last_ts": last,
        "created_at": NOW - 86400, "updated_at": NOW - 60,
        "counts": counts,
        "window": {"first_ts": first, "last_ts": last},
        "series": series, "series_truncated": False,
        "burst": burst or {"measured": False,
                           "method": "zscore_month_messages_v1",
                           "threshold": 2.0, "reason": "insufficient_months",
                           "active_months": len(series), "mean": None,
                           "std": None, "months": []},
        "gaps": gaps or [], "returns": returns or [],
        "coverage": coverage, "time_source": "messages",
        "metrics": {
            "episodes": _metric("episodes", counts["episodes"],
                                coverage=coverage["status"]),
            "messages": _metric("messages", counts["messages"],
                                coverage=coverage["status"]),
        },
    }


COV_COMPLETE = {"status": "complete",
                "periods": [{"period": "2024-01", "present": True,
                             "status": "complete", "msgs_total": 5,
                             "verified_unique": 5, "share": 1.0}],
                "gaps": []}
COV_PARTIAL = {"status": "partial",
               "periods": [{"period": "2022-01", "present": True,
                            "status": "partial", "msgs_total": 4,
                            "verified_unique": 2, "share": 0.5}],
               "gaps": ["2022-02", "2022-03", "2022-04"]}
COV_UNKNOWN = {"status": "unknown", "periods": [], "gaps": []}

T_MULTI = {
    "enabled": True, "state": "ok", "chat_id": CHAT_ID, "period": "all",
    "generated_at": NOW, "limit": 20, "offset": 0, "has_more": False,
    "total_registered": 4, "coverage": COV_COMPLETE,
    "period_status": "not_applicable",
    "totals": {"topics": 4, "episodes": 5, "messages": 9, "participants": 3},
    "totals_scope": "page",
    "topics": [
        _topic(7, "eda", "Еда и готовка",
               {"episodes": 2, "messages": 5, "participants": 2,
                "active_days": 3, "active_weeks": 2, "active_months": 3},
               _series([("2024-01", 1, 3), ("2024-02", 0, 1),
                        ("2024-03", 1, 1)]),
               COV_COMPLETE, first=_ts(2024, 1, 5), last=_ts(2024, 3, 9),
               burst={"measured": True, "method": "zscore_month_messages_v1",
                      "threshold": 2.0, "reason": None, "active_months": 3,
                      "mean": 1.667, "std": 1.247,
                      "months": [{"period": "2024-01", "messages": 3,
                                  "zscore": 2.4}]}),
        _topic(8, "rabota", "Работа",
               {"episodes": 2, "messages": 3, "participants": 2,
                "active_days": 2, "active_weeks": 2, "active_months": 2},
               _series([("2022-01", 1, 2), ("2023-01", 1, 1)]),
               COV_COMPLETE, first=_ts(2022, 1, 10),
               last=_ts(2023, 1, 2),
               gaps=[{"from_period": "2022-01", "to_period": "2023-01",
                      "missing_months": 11, "gap_days": 357}],
               returns=[{"period": "2023-01", "after_gap_months": 12,
                         "gap_days": 357}]),
        _topic(9, "bezymyannaya", "",
               {"episodes": 1, "messages": 1, "participants": 1,
                "active_days": 1, "active_weeks": 1, "active_months": 1},
               _series([("2024-05", 1, 1)]), COV_COMPLETE,
               first=_ts(2024, 5, 1), last=_ts(2024, 5, 1)),
        # Зарегистрирована, но связей нет: измеренный 0 при НЕИЗВЕСТНОМ
        # покрытии — UI обязан показать покрытие, а не «полные данные».
        _topic(10, "pustaya", "Пустая",
               {"episodes": 0, "messages": 0, "participants": 0,
                "active_days": 0, "active_weeks": 0, "active_months": 0},
               [], COV_UNKNOWN, first=None, last=None),
    ],
    "metrics": {"topics": _metric("topics", 4),
                "episodes": _metric("episodes", 5),
                "messages": _metric("messages", 9)},
}

T_PARTIAL = {
    "enabled": True, "state": "ok", "chat_id": CHAT_ID, "period": "all",
    "generated_at": NOW, "limit": 20, "offset": 0, "has_more": False,
    "total_registered": 2, "coverage": COV_PARTIAL,
    "period_status": "not_applicable",
    "totals": {"topics": 2, "episodes": 3, "messages": 8, "participants": 2},
    "totals_scope": "page",
    "topics": T_MULTI["topics"][:2],
    "metrics": {"topics": _metric("topics", 2, "partial", "partial"),
                "episodes": _metric("episodes", 3, "partial", "partial"),
                "messages": _metric("messages", 8, "partial", "partial")},
}

T_EMPTY = {
    "enabled": True, "state": "ok", "chat_id": CHAT_ID, "period": "all",
    "generated_at": NOW, "limit": 20, "offset": 0, "has_more": False,
    "total_registered": 0, "coverage": COV_UNKNOWN,
    "period_status": "not_applicable",
    "totals": {"topics": 0, "episodes": 0, "messages": 0, "participants": 0},
    "totals_scope": "page", "topics": [], "metrics": {
        "topics": _metric("topics", 0, "ok", "unknown"),
        "episodes": _metric("episodes", 0, "ok", "unknown"),
        "messages": _metric("messages", 0, "ok", "unknown")},
}

T_UNKNOWN_PERIOD = dict(T_EMPTY, period="2019-01", period_status="unknown",
                        totals={"topics": None, "episodes": None,
                                "messages": None, "participants": None},
                        metrics={
                            "topics": _metric("topics", None, "unsupported",
                                              "unknown"),
                            "episodes": _metric("episodes", None,
                                                "unsupported", "unknown"),
                            "messages": _metric("messages", None,
                                                "unsupported", "unknown")})

DETAIL_EDA = dict(T_MULTI["topics"][0])
DETAIL_EDA.update({
    "links": [
        {"link_key": "ep:e-1", "episode_id": "e-1", "story_id": None,
         "source_ref_from": "%d:tg:101" % CHAT_ID,
         "source_ref_to": "%d:tg:102" % CHAT_ID, "weight": 1.0},
        {"link_key": "ep:e-2", "episode_id": "e-2", "story_id": None,
         "source_ref_from": None, "source_ref_to": None, "weight": 1.0},
        {"link_key": "st:st-1", "episode_id": None, "story_id": "st-1",
         "source_ref_from": None, "source_ref_to": None, "weight": 1.0},
    ],
    "links_total": 3, "links_truncated": False,
    "episode_ids": ["e-1", "e-2"], "episode_ids_total": 2,
    "message_refs": ["%d:tg:101" % CHAT_ID, "%d:tg:102" % CHAT_ID],
    "message_refs_total": 2,
    "resolved_from": [{"topic_id": 7, "topic_key": "eda", "state": "active",
                       "merged_into": None}],
    "generated_at": NOW,
})

EPISODE_STUB = {
    "episode_id": "e-1", "chat_id": CHAT_ID, "what_happened": "Готовили ужин",
    "participants": {"primary": ["7", "12"], "others_count": 0},
    "linked_messages": {"count": 2, "label": "сообщений: 2"},
    "story": {"linked": False}, "discovery_label": "смысловой",
    "discovery_kind": "semantic", "claims_count": 1,
    "participants_coherence": {"state": "ok", "note": ""},
    "verification": {"status": "unknown", "source": "none"},
    "retrievable": True, "discovered_at": NOW - 3600,
    "processed_at": NOW - 1800, "event_start": _ts(2024, 1, 5),
}

STORY_STUB = {
    "enabled": True, "state": "ok", "chat_id": CHAT_ID,
    "story": {"story_id": "st-1", "title": "Ужин", "summary": "…",
              "participants": ["7"], "claims": [], "state": "open",
              "verification": "unknown", "expected_version": 1,
              "excluded_from_retrieval": False, "event_start_ts": _ts(2024, 1, 5),
              "discovered_at": NOW - 3600, "updated_at": NOW - 60,
              "display_names": []},
    "episodes": [], "versions": [], "contradictions": [],
    "redirected": False, "original": {"state": "unknown", "links": []},
    "related_beliefs": {"available": False, "items": []},
    "manage_enabled": True,
}
STORY_SUMMARY = {
    "enabled": True, "state": "ok", "chat_id": CHAT_ID,
    "counters": {"total": 0, "new_window": 0, "extended_window": 0,
                 "contradictions_window": 0, "pending_verification": 0,
                 "excluded_from_retrieval": 0},
    "window_hours": 24, "progress": {}, "generated_at": NOW,
    "manage_enabled": True,
}
STORY_FEED = {"enabled": True, "state": "ok", "chat_id": CHAT_ID,
              "cursor": 0, "has_more": False, "events": []}
EPISODE_FEED = {"enabled": True, "state": "empty", "chat_id": CHAT_ID,
                "items": [], "total_ready": 0, "total_episodes": 0,
                "requires_recovery": None, "generated_at": NOW}


def _api_handler(state):
    import urllib.parse

    def _handler(route, request):
        path = urllib.parse.urlparse(request.url).path
        if path.endswith("/api/me"):
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(M.ME_JSON))
            return
        if path.endswith("/api/status"):
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(M.STATUS_STUB))
            return
        if path.endswith("/api/memory/topics"):
            period = urllib.parse.parse_qs(
                urllib.parse.urlparse(request.url).query).get("period", [""])[0]
            if period == "2019-01":
                payload = T_UNKNOWN_PERIOD
            else:
                payload = state["catalog"]
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(payload))
            return
        if "/api/memory/topics/" in path:
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(DETAIL_EDA))
            return
        if "/api/episodes/feed" in path:
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(EPISODE_FEED))
            return
        if "/api/episodes/" in path:
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(EPISODE_STUB))
            return
        if path.endswith("/api/stories/summary"):
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(STORY_SUMMARY))
            return
        if path.endswith("/api/stories/feed"):
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(STORY_FEED))
            return
        if "/api/stories/" in path and request.method == "GET":
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(STORY_STUB))
            return
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps(M._stub_for(request.url)))

    return _handler


PROBE = r"""
(() => {
  const de = document.documentElement;
  const card = document.querySelector('[data-memory-topics]');
  const text = (sel) => {
    const el = document.querySelector(sel);
    return el ? el.textContent.replace(/\s+/g, ' ').trim() : '';
  };
  const topics = Array.from(
    document.querySelectorAll('[data-memory-topic]'));
  return {
    innerWidth: window.innerWidth,
    docOverflow: de.scrollWidth > window.innerWidth + 1
      || document.body.scrollWidth > window.innerWidth + 1,
    card: !!card,
    topics: topics.length,
    keys: topics.map(e => e.getAttribute('data-memory-topic')),
    bars: document.querySelectorAll(
      '[data-memory-topic-series] .topics-series__bar').length,
    marks: document.querySelectorAll(
      '[data-memory-topics-list] .topics-item__marks .badge').length,
    coverage: text('[data-memory-topics-coverage]'),
    totalBadge: text('[data-memory-topics-total]'),
    empty: text('[data-memory-topics-empty]'),
    unknown: text('[data-memory-topics-unknown]'),
    totals: text('[data-memory-topics-totals]'),
    error: text('[data-memory-topics-error]'),
    detail: !!document.querySelector('[data-memory-topic-detail]'),
    detailText: text('[data-memory-topic-detail]'),
    linkButtons: document.querySelectorAll(
      '[data-memory-topic-links] button').length,
    techVisible: !!document.querySelector('[data-memory-topic-tech]'),
    route: (window.location.hash || '').split('?')[0],
  };
})()
"""


def _run():
    from playwright.sync_api import sync_playwright
    httpd, port = _start_server()
    result = {"probes": {}, "screenshots": [], "console_errors": [],
              "failures": []}
    failures = result["failures"]
    url = "http://127.0.0.1:%d/web/index.html" % port

    def fail(where, msg):
        failures.append("[%s] %s" % (where, msg))

    def check_common(where, probe):
        if not probe["card"]:
            fail(where, "карточка data-memory-topics не найдена")
        if probe["docOverflow"]:
            fail(where, "horizontal overflow: scrollWidth > innerWidth")
        if probe["error"]:
            fail(where, "неожиданная ошибка: " + probe["error"])

    def open_memory(page):
        """Реальный пользовательский путь: boot → «Память» → вкладка
        «Память» (активная вкладка меняется ПОСЛЕ прихода me/чата — так
        работают watcher'ы; прямой deep-link тоже поддержан boot-догрузкой)."""
        page.goto(url + "#/", wait_until="load")
        for _ in range(60):
            if page.evaluate(
                    "() => document.body.classList.contains('app-ready')"):
                break
            page.wait_for_timeout(200)
        page.evaluate("() => { window.location.hash = '#/memory'; }")
        page.wait_for_timeout(900)
        page.evaluate("() => { window.location.hash = '#/memory/rag'; }")
        for _ in range(60):
            if page.query_selector("[data-memory-topics]"):
                return
            page.wait_for_timeout(250)
        fail("open", "карточка тем не появилась на #/memory/rag")

    def wait_loaded(page):
        for _ in range(40):
            probe = page.evaluate(PROBE)
            if probe["card"] and (probe["topics"] or probe["empty"]):
                return probe
            page.wait_for_timeout(250)
        return page.evaluate(PROBE)

    def click_topic(page, key):
        return page.evaluate(
            """(k) => {
                 const el = document.querySelector(
                   '[data-memory-topic="' + k + '"]');
                 if (!el) return false;
                 el.click();
                 return true;
               }""", key)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for label, viewport, mobile, state_name in (
                    ("desktop_multi", {"width": 1280, "height": 800}, False,
                     "multi"),
                    ("mobile_multi", {"width": 390, "height": 844}, True,
                     "multi"),
                    ("desktop_partial", {"width": 1280, "height": 800}, False,
                     "partial"),
                    ("mobile_partial", {"width": 390, "height": 844}, True,
                     "partial"),
                    ("desktop_empty", {"width": 1280, "height": 800}, False,
                     "empty"),
            ):
                catalog = {"multi": T_MULTI, "partial": T_PARTIAL,
                           "empty": T_EMPTY}[state_name]
                ctx = browser.new_context(viewport=viewport, is_mobile=mobile,
                                          has_touch=mobile,
                                          reduced_motion="reduce")
                ctx.add_init_script(M.TMA_STUB)
                # Активная область — реальный чат из /api/access/chats:
                # темы принадлежат чату (global admin без сохранённого
                # выбора видит честное «Выберите чат», но для контракта
                # каталога нужен детерминированный scope).
                ctx.add_init_script(
                    "try { localStorage.setItem("
                    "'adminbot.active_chat_id', '%d'); } catch (e) {}"
                    % CHAT_ID)
                ctx.route("**/api/**", _api_handler({"catalog": catalog}))
                page = ctx.new_page()
                page.on("pageerror", lambda e, L=label: result[
                    "console_errors"].append("%s pageerror: %s"
                                             % (L, str(e)[:300])))
                page.on("console", lambda m, L=label: result[
                    "console_errors"].append("%s console: %s"
                                             % (L, m.text[:300]))
                    if m.type == "error" else None)
                open_memory(page)
                probe = wait_loaded(page)
                result["probes"][label] = probe
                check_common(label, probe)
                if state_name == "empty":
                    if probe["topics"]:
                        fail(label, "пустой каталог показывает %s тем"
                             % probe["topics"])
                    if "Темы ещё не зарегистрированы" not in probe["empty"]:
                        fail(label, "нет честного empty-текста: "
                             + probe["empty"][:120])
                    if probe["totals"]:
                        fail(label, "итоги показаны без зарегистрированных тем")
                    if "неизвестно" not in probe["coverage"]:
                        fail(label, "coverage не помечен неизвестным: "
                             + probe["coverage"])
                    if "в каталоге: 0" not in probe["totalBadge"]:
                        fail(label, "счётчик зарегистрированных тем не показан: "
                             + probe["totalBadge"])
                    # чистый empty-state — отдельный скриншот ДО периода
                    shot_empty = os.path.join(
                        SHOT_DIR, "_ui_lp11c_empty_desktop.png")
                    card = page.query_selector("[data-memory-topics]")
                    if card:
                        card.scroll_into_view_if_needed()
                        page.wait_for_timeout(250)
                    page.screenshot(path=shot_empty, full_page=False)
                    result["screenshots"].append(shot_empty)
                    # неизвестный период — «неизвестно», не ноль
                    page.fill("[data-memory-topics-period]", "2019-01")
                    page.evaluate(
                        """() => {
                             const b = Array.from(document.querySelectorAll(
                               '[data-memory-topics-filters] button'))
                               .find(x => x.textContent.trim() === 'Применить');
                             if (b) b.click();
                           }""")
                    page.wait_for_timeout(700)
                    unknown = page.evaluate(PROBE)
                    result["probes"][label + "_unknown_period"] = unknown
                    if "неизвестно" not in unknown["unknown"]:
                        fail(label, "unknown-период не отрисован честно: "
                             + unknown["unknown"][:120])
                    if unknown["topics"]:
                        fail(label, "unknown-период показывает темы")
                    shot = os.path.join(SHOT_DIR,
                                        "_ui_lp11c_unknown_period_desktop.png")
                    card = page.query_selector("[data-memory-topics]")
                    if card:
                        card.scroll_into_view_if_needed()
                        page.wait_for_timeout(250)
                    page.screenshot(path=shot, full_page=False)
                    result["screenshots"].append(shot)
                else:
                    expected = 4 if state_name == "multi" else 2
                    if probe["topics"] != expected:
                        fail(label, "тем %s (ожидалось %s)"
                             % (probe["topics"], expected))
                    if state_name == "partial":
                        if "частичное" not in probe["coverage"]:
                            fail(label, "coverage не частичный: "
                                 + probe["coverage"])
                        if "эпизодов 3" not in probe["totals"]:
                            fail(label, "итоги страницы не совпадают: "
                                 + probe["totals"])
                        if probe["marks"] < 1:
                            fail(label, "пауза/возврат не отрисованы")
                    if state_name == "multi":
                        if probe["bars"] < 6:
                            fail(label, "серия тем не отрисована: %s столбиков"
                                 % probe["bars"])
                        if "bezymyannaya" not in probe["keys"]:
                            fail(label, "тема без имени не показана ключом")
                    # карточка темы НА МЕСТЕ, без смены маршрута
                    before_route = probe["route"]
                    if not click_topic(page, "eda"):
                        fail(label, "тема eda не найдена для раскрытия")
                    opened = None
                    for _ in range(40):
                        opened = page.evaluate(PROBE)
                        if opened["detail"] and opened["techVisible"]:
                            break
                        page.wait_for_timeout(150)
                    result["probes"][label + "_detail"] = opened
                    if not opened["detail"]:
                        fail(label, "карточка темы не открылась")
                    if opened["route"] != before_route:
                        fail(label, "раскрытие темы сменило маршрут: %s → %s"
                             % (before_route, opened["route"]))
                    if "эпизодов: 2" not in opened["detailText"]:
                        fail(label, "счётчики карточки не совпадают: "
                             + opened["detailText"][:160])
                    if opened["linkButtons"] < 3:
                        fail(label, "back-links не отрисованы: %s кнопок"
                             % opened["linkButtons"])
                    if not opened["techVisible"]:
                        fail(label, "технические детали отсутствуют")
                    # back-link → существующая карточка эпизода
                    page.evaluate(
                        """() => {
                             const b = Array.from(document.querySelectorAll(
                               '[data-memory-topic-links] button'))
                               .find(x => x.textContent.includes('эпизод'));
                             if (b) b.click();
                           }""")
                    episode_card = False
                    for _ in range(20):
                        if page.query_selector("[data-episode-card]"):
                            episode_card = True
                            break
                        page.wait_for_timeout(150)
                    if not episode_card:
                        fail(label, "back-link не открыл карточку эпизода")
                    shot = os.path.join(
                        SHOT_DIR, "_ui_lp11c_%s_%s.png"
                        % (state_name, "mobile" if mobile else "desktop"))
                    card = page.query_selector("[data-memory-topics]")
                    if card:
                        card.scroll_into_view_if_needed()
                        page.wait_for_timeout(250)
                    page.screenshot(path=shot, full_page=False)
                    result["screenshots"].append(shot)
                ctx.close()
            browser.close()
    finally:
        httpd.shutdown()
    bad_console = [line for line in result["console_errors"]
                   if any(marker in line for marker in (
                       "pageerror", "TypeError", "ReferenceError",
                       "SyntaxError", "CompileError", "Uncaught"))]
    for line in bad_console:
        fail("console", line)
    with open(RAW, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    if failures:
        print("LP11C-TOPICS-E2E-FAIL:")
        for item in failures:
            print(" -", item)
        return 1
    print("LP11C-TOPICS-E2E-OK  (probes=%d, screenshots=%d)"
          % (len(result["probes"]), len(result["screenshots"])))
    return 0


if __name__ == "__main__":
    sys.exit(_run())
