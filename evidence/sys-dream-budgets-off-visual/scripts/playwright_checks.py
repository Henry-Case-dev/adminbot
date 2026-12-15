#!/usr/bin/env python3
"""Playwright Chromium rendered checks for SYS-DREAM-BUDGETS-OFF visual scope.

Candidate: 9c8c3b0cef549394ef7dd810a56a2fd282f51055.
Serves real `web/index.html` + `web/app.js` + `web/static/*` from the worktree
via the isolated local stand (`stand_server.py --all`), synthetic API only.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent
sys.path.insert(0, str(HERE))

from playwright.sync_api import sync_playwright  # noqa: E402

TMA_STUB = r"""
try {
  sessionStorage.setItem('adminbot.initData',
    'user=%7B%22id%22%3A5885953495%7D&hash=audit');
} catch (e) {}
window.Telegram = { WebApp: {
  initData: 'user=%7B%22id%22%3A5885953495%7D&hash=audit',
  initDataUnsafe: { user: { id: 5885953495, first_name: 'Audit' } },
  themeParams: {}, colorScheme: 'dark',
  get viewportStableHeight() { return window.innerHeight || 800; },
  safeAreaInset: { top: 0, bottom: 0, left: 0, right: 0 },
  contentSafeAreaInset: { top: 0, bottom: 0, left: 0, right: 0 },
  ready() {}, expand() {}, setHeaderColor() {}, setBackgroundColor() {},
  setBottomBarColor() {}, isExpanded: true,
  onEvent() {}, offEvent() {},
  BackButton: { show() {}, hide() {}, onClick() {}, offClick() {} },
} };
"""

VIEWPORTS = [(1280, 900), (390, 844), (320, 640)]

EXPECTED_STATUS_LABELS = {
    "ok": "",
    "unchanged": "без нового вывода",
    "error": "ошибка",
    "window_skip": "вне окна — отложено до окна",
    "budget_skip": "пропущено: дневной лимит",
    "budget_override": "ручной запуск поверх лимита",
    "gate_disabled": "сон выключен для этого чата",
    "gate_override": "ручной запуск поверх рубильника",
    "cluster_deferred": "отложено на следующий прогон (очередь групп)",
    "duplicate": "все выводы — дубликаты",
    "no_anchors": "мало исторических опор",
    "cooldown": "слишком рано (cooldown)",
    "daily_limit": "дневной лимит прогонов",
    "insufficient_evidence": "мало независимых доказательств",
    "disabled": "выключено",
    "some_new_code": "some_new_code",
}

CHECKS: list[dict] = []
CAPTURES: dict = {}
RAW_STATES: list[dict] = []
PNG_DIR = EVIDENCE / "png"


def norm(value: str) -> str:
    return " ".join(str(value or "").split())


def check(name: str, cond: bool, detail=None) -> bool:
    ok = bool(cond)
    CHECKS.append({"check": name, "ok": ok,
                   "detail": None if ok else detail})
    return ok


def record(prefix: str, value: dict) -> None:
    CAPTURES[prefix] = value
    RAW_STATES.append({"name": prefix, "captured": value})


GEOM_JS = r"""(sel) => {
  const el = document.querySelector(sel);
  if (!el) return { exists: false, sel };
  const r = el.getBoundingClientRect();
  const st = getComputedStyle(el);
  const parent = el.parentElement;
  const pr = parent ? parent.getBoundingClientRect() : null;
  const hit = (() => {
    const cx = Math.min(Math.max(r.left + r.width / 2, 1), window.innerWidth - 1);
    const cy = Math.min(Math.max(r.top + r.height / 2, 1), window.innerHeight - 1);
    const h = document.elementFromPoint(cx, cy);
    return h ? { tag: h.tagName, cls: String(h.className || '').slice(0, 80),
                 inside: el.contains(h), covered: !el.contains(h) } : null;
  })();
  return {
    exists: true, sel,
    text: (el.innerText || '').replace(/\s+/g, ' ').trim(),
    visible: r.width > 0 && r.height > 0 && st.display !== 'none'
      && st.visibility !== 'hidden' && parseFloat(st.opacity || '1') > 0.01,
    rect: { x: r.x, y: r.y, w: r.width, h: r.height,
            left: r.left, right: r.right, top: r.top, bottom: r.bottom },
    parentRect: pr ? { left: pr.left, right: pr.right, top: pr.top,
                       bottom: pr.bottom, w: pr.width, h: pr.height } : null,
    innerWidth: window.innerWidth, innerHeight: window.innerHeight,
    docScrollWidth: document.documentElement.scrollWidth,
    pageOverflow: document.documentElement.scrollWidth - window.innerWidth,
    scrollXOverflow: el.scrollWidth - el.clientWidth,
    scrollYOverflow: el.scrollHeight - el.clientHeight,
    fontSize: st.fontSize, color: st.color, display: st.display,
    fontFamily: st.fontFamily,
    insideParent: !pr || (r.left >= pr.left - 2 && r.right <= pr.right + 2
      && r.top >= pr.top - 2 && r.bottom <= pr.bottom + 2),
    insideViewportX: r.left >= -1 && r.right <= window.innerWidth + 1,
    hit,
  };
}"""

STATUS_PROBE_JS = r"""() => {
  const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  const vm = window.__adminbotVm || {};
  const txt = (sel) => norm((document.querySelector(sel) || {}).innerText || '');
  const tabs = [...document.querySelectorAll('[data-intel-tab-btn]')].map((b) => {
    const r = b.getBoundingClientRect();
    return { id: b.getAttribute('data-intel-tab-btn'), text: norm(b.innerText),
             role: b.getAttribute('role'), ariaSelected: b.getAttribute('aria-selected'),
             ariaCurrent: b.getAttribute('aria-current'), tabIndex: b.tabIndex,
             active: b.classList.contains('is-active'),
             visible: r.width > 0 && r.height > 0 };
  });
  const sections = [...document.querySelectorAll('[data-intel-section]')].map((el) => {
    const r = el.getBoundingClientRect();
    return { id: el.getAttribute('data-intel-section'), visible: r.width > 0 && r.height > 0,
             h: r.height, w: r.width };
  });
  const rectOf = (sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { left: r.left, right: r.right, top: r.top, bottom: r.bottom,
             w: r.width, h: r.height,
             scrollW: el.scrollWidth, clientW: el.clientWidth };
  };
  return {
    viewport: { w: window.innerWidth, h: window.innerHeight },
    pageOverflow: document.documentElement.scrollWidth - window.innerWidth,
    activeTab: vm.activeTab, route: vm.route,
    statusRibbonTab: vm.statusRibbonTab,
    tabs, sections,
    tablist: (() => {
      const el = document.querySelector('[data-intel-switcher]');
      if (!el) return null;
      const r = el.getBoundingClientRect();
      const st = getComputedStyle(el);
      return { role: el.getAttribute('role'), ariaLabel: el.getAttribute('aria-label'),
               display: st.display, visible: r.width > 0 && r.height > 0 };
    })(),
    text: {
      sleep: txt('[data-status-sleep]'),
      beliefsReason: txt('.ribbon--beliefs .ribbon-empty__reason'),
      paradigmsReason: txt('.ribbon--paradigms .ribbon-empty__reason'),
      traitsReason: txt('.ribbon--traits .ribbon-empty__reason'),
      intelWidget: txt('[data-intel-widget]'),
    },
    rects: {
      intel: rectOf('[data-intel-widget]'),
      sleep: rectOf('[data-status-sleep]'),
      beliefs: rectOf('.ribbon--beliefs'),
      paradigms: rectOf('.ribbon--paradigms'),
      traits: rectOf('.ribbon--traits'),
    },
    aria: {
      sleepRefresh: (() => {
        const b = document.querySelector('[data-status-sleep] button');
        return b ? { label: b.getAttribute('aria-label'), title: b.getAttribute('title') } : null;
      })(),
      intelRefresh: (() => {
        const b = document.querySelector('[data-intel-widget] button');
        return b ? { label: b.getAttribute('aria-label'), title: b.getAttribute('title') } : null;
      })(),
    },
    chatScope: {
      triggerText: txt('.scope-trigger'),
      triggerRect: rectOf('.scope-trigger'),
      titleText: txt('.header-title-wrap'),
      titleRect: rectOf('.header-title-wrap'),
    },
  };
}"""

HISTORY_PROBE_JS = r"""() => {
  const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  const vm = window.__adminbotVm || {};
  const rows = [...document.querySelectorAll('[data-module-history-row]')].map((r, idx) => {
    const stEl = r.querySelector('.module-history__status');
    const sr = stEl ? stEl.getBoundingClientRect() : null;
    const rr = r.getBoundingClientRect();
    const children = [...r.children].map((ch) => {
      const cr = ch.getBoundingClientRect();
      return { tag: ch.tagName, cls: String(ch.className || '').slice(0, 80),
               text: norm(ch.innerText).slice(0, 120),
               left: cr.left, right: cr.right, top: cr.top, bottom: cr.bottom,
               w: cr.width, h: cr.height };
    });
    let overlap = false;
    for (let i = 0; i < children.length; i += 1) {
      for (let j = i + 1; j < children.length; j += 1) {
        const a = children[i], b = children[j];
        const ix = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const iy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (ix > 2 && iy > 2) overlap = true;
      }
    }
    return {
      idx,
      key: r.getAttribute('data-history-row-key'),
      statusCode: r.getAttribute('data-history-status'),
      text: norm(r.innerText),
      statusText: norm(stEl ? stEl.innerText : ''),
      statusTitle: stEl ? (stEl.getAttribute('title') || '') : '',
      kindText: norm((r.querySelector('.badge') || {}).innerText || ''),
      visible: rr.width > 0 && rr.height > 0,
      rect: { left: rr.left, right: rr.right, top: rr.top, bottom: rr.bottom,
              w: rr.width, h: rr.height },
      statusRect: sr ? { left: sr.left, right: sr.right, top: sr.top,
                         bottom: sr.bottom, w: sr.width, h: sr.height,
                         scrollW: stEl.scrollWidth, clientW: stEl.clientWidth,
                         scrollH: stEl.scrollHeight, clientH: stEl.clientHeight } : null,
      statusInsideRow: sr ? (sr.left >= rr.left - 2 && sr.right <= rr.right + 2
        && sr.top >= rr.top - 2 && sr.bottom <= rr.bottom + 2) : null,
      childrenOverlap: overlap,
      children,
    };
  });
  const filter = document.querySelector('#module-history-filter');
  const label = document.querySelector('label[for="module-history-filter"]');
  const panel = document.querySelector('[data-module-history]');
  const pr = panel ? panel.getBoundingClientRect() : null;
  return {
    viewport: { w: window.innerWidth, h: window.innerHeight },
    pageOverflow: document.documentElement.scrollWidth - window.innerWidth,
    route: vm.route, workspaceTab: vm.workspaceTab,
    rowCount: rows.length,
    rows,
    filter: filter ? {
      value: filter.value,
      labelText: label ? norm(label.innerText) : '',
      options: [...filter.options].map((o) => ({ value: o.value, label: norm(o.textContent) })),
    } : null,
    panel: pr ? { left: pr.left, right: pr.right, top: pr.top, bottom: pr.bottom,
                  w: pr.width, h: pr.height,
                  scrollW: panel.scrollWidth, clientW: panel.clientWidth } : null,
    refresh: (() => {
      const b = panel ? panel.querySelector('button[aria-label]') : null;
      return b ? { label: b.getAttribute('aria-label'), title: b.getAttribute('title') } : null;
    })(),
  };
}"""

OVERVIEW_PROBE_JS = r"""() => {
  const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  const vm = window.__adminbotVm || {};
  const panel = document.querySelector('[data-dream-panel]');
  const rows = [...document.querySelectorAll('[data-overview-history-row]')].map((r) => {
    const rr = r.getBoundingClientRect();
    const st = r.querySelector('.module-history__status');
    const sr = st ? st.getBoundingClientRect() : null;
    return { text: norm(r.innerText), statusText: norm(st ? st.innerText : ''),
             key: r.getAttribute('data-history-row-key'),
             rect: { left: rr.left, right: rr.right, top: rr.top, bottom: rr.bottom },
             statusRect: sr ? { left: sr.left, right: sr.right, top: sr.top,
                                bottom: sr.bottom, w: sr.width, h: sr.height } : null,
             contained: sr ? (sr.left >= rr.left - 2 && sr.right <= rr.right + 2
               && sr.top >= rr.top - 2 && sr.bottom <= rr.bottom + 2) : null };
  });
  const panelRect = panel ? panel.getBoundingClientRect() : null;
  return {
    viewport: { w: window.innerWidth, h: window.innerHeight },
    pageOverflow: document.documentElement.scrollWidth - window.innerWidth,
    route: vm.route, workspaceTab: vm.workspaceTab,
    hasDreamPanel: !!panel,
    panelText: panel ? norm(panel.innerText) : '',
    nowText: norm((document.querySelector('[data-overview-history-now]') || {}).innerText || ''),
    rows,
    panel: panelRect ? { left: panelRect.left, right: panelRect.right,
                         top: panelRect.top, bottom: panelRect.bottom,
                         scrollW: panel.scrollWidth, clientW: panel.clientWidth } : null,
    refresh: (() => {
      const b = panel ? panel.querySelector('button[aria-label]') : null;
      return b ? { label: b.getAttribute('aria-label'), title: b.getAttribute('title') } : null;
    })(),
    chatScope: {
      triggerText: norm((document.querySelector('.scope-trigger') || {}).innerText || ''),
      triggerRect: (() => {
        const el = document.querySelector('.scope-trigger');
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return { left: r.left, right: r.right, top: r.top, bottom: r.bottom,
                 w: r.width, h: r.height };
      })(),
    },
  };
}"""


def scroll_to(page, selector: str) -> None:
    page.evaluate(
        "(sel) => { const el = document.querySelector(sel);"
        " if (el) el.scrollIntoView({block: 'center', inline: 'nearest'}); }",
        selector)
    page.wait_for_timeout(250)


def shot(page, name: str) -> None:
    PNG_DIR.mkdir(parents=True, exist_ok=True)
    stem = name[:-4] if name.endswith(".png") else name
    path = PNG_DIR / f"playwright-{stem}.png"
    page.screenshot(path=str(path), full_page=False)
    CAPTURES.setdefault("screenshots", []).append({"name": path.name,
                                                    "bytes": path.stat().st_size})


def check_geom(page, selector: str, prefix: str, *, contains=(), excludes=(),
               require_parent=True) -> dict:
    scroll_to(page, selector)
    g = page.evaluate(GEOM_JS, selector)
    check(f"{prefix}: element exists", g.get("exists"), g)
    if not g.get("exists"):
        return g
    text = g.get("text", "")
    check(f"{prefix}: visible", g.get("visible"), g)
    check(f"{prefix}: inside parent", g.get("insideParent") or not require_parent, g)
    check(f"{prefix}: inside viewport x", g.get("insideViewportX"), g)
    check(f"{prefix}: no horizontal page overflow",
          g.get("pageOverflow", 99) <= 1, g)
    check(f"{prefix}: no own x clipping",
          g.get("scrollXOverflow", 99) <= 2, g)
    check(f"{prefix}: no own y clipping",
          g.get("scrollYOverflow", 99) <= 2, g)
    hit = g.get("hit") or {}
    check(f"{prefix}: not covered", not hit.get("covered"), g)
    for needle in contains:
        check(f"{prefix}: contains {needle!r}", needle in text, text)
    for needle in excludes:
        check(f"{prefix}: excludes {needle!r}", needle not in text, text)
    try:
        size = float(str(g.get("fontSize", "0")).replace("px", ""))
    except Exception:
        size = 0
    check(f"{prefix}: readable font >= 10px", size >= 10, g.get("fontSize"))
    color = str(g.get("color", ""))
    check(f"{prefix}: text color visible/opaque",
          color and "rgba(0, 0, 0, 0)" not in color, color)
    return g


def open_page(browser, scenario: dict, viewport, route: str):
    width, height = viewport
    ctx = browser.new_context(viewport={"width": width, "height": height})
    ctx.add_init_script(TMA_STUB)
    page = ctx.new_page()
    errors = []
    failed = []
    page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text[:300]}")
            if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)[:300]))
    page.on("requestfailed", lambda r: failed.append(
        f"{r.method} {r.url.replace(scenario['base'], '')}: {r.failure}"))
    url = scenario["base"] + "/web/index.html" + route
    page.goto(url, wait_until="load", timeout=30000)
    page.wait_for_selector(".app-shell", timeout=15000)
    return ctx, page, errors, failed


def wait_status_ready(page) -> None:
    page.wait_for_function(
        """() => {
          const vm = window.__adminbotVm;
          return !!(vm && vm.me && vm.cognition && vm.cognition.generated_at
            && vm.cognitionParadigmsReason != null
            && vm.cognitionTraitsReason != null
            && document.querySelector('[data-status-sleep]')
            && document.querySelector('[data-intel-widget]'));
        }""", timeout=15000)
    page.wait_for_timeout(450)


def wait_overview_ready(page) -> None:
    page.wait_for_function(
        """() => {
          const vm = window.__adminbotVm;
          return !!(vm && vm.workspaceModule && vm.workspaceModule.id === 'mod_sleep'
            && vm.workspaceTab === 'overview'
            && document.querySelectorAll('[data-overview-history-row]').length > 0);
        }""", timeout=15000)
    page.wait_for_timeout(300)


def wait_history_ready(page) -> None:
    page.wait_for_function(
        """() => {
          const vm = window.__adminbotVm;
          return !!(vm && vm.workspaceModule && vm.workspaceModule.id === 'mod_sleep'
            && vm.workspaceTab === 'history'
            && document.querySelectorAll('[data-module-history-row]').length > 0);
        }""", timeout=15000)
    page.wait_for_timeout(300)


def select_tab(page, tab_id: str) -> None:
    page.click(f'[data-intel-tab-btn="{tab_id}"]')
    page.wait_for_timeout(180)


def probe_status(page):
    return page.evaluate(STATUS_PROBE_JS)


def check_status_common(prefix: str, probe: dict, viewport, *, scenario: str) -> None:
    width, _ = viewport
    check(f"{prefix}: no page horizontal overflow",
          probe["pageOverflow"] <= 1, probe["pageOverflow"])
    for key in ("intel", "sleep"):
        r = probe["rects"].get(key)
        if r:
            check(f"{prefix}: {key} container no overflow",
                  r["scrollW"] <= r["clientW"] + 1,
                  f"{r['scrollW']} vs {r['clientW']}")
            check(f"{prefix}: {key} container within viewport x",
                  r["left"] >= -1 and r["right"] <= width + 1, r)
    if width < 768:
        check(f"{prefix}: mobile tabs visible", bool(probe["tablist"])
              and probe["tablist"].get("visible")
              and probe["tablist"].get("display") != "none",
              probe.get("tablist"))
    else:
        check(f"{prefix}: desktop tabs hidden", not probe["tablist"]
              or probe["tablist"].get("display") == "none",
              probe.get("tablist"))
    ar = probe.get("aria") or {}
    check(f"{prefix}: sleep refresh has accessible name",
          bool(ar.get("sleepRefresh") and ar["sleepRefresh"].get("label")),
          ar.get("sleepRefresh"))
    check(f"{prefix}: intel refresh has accessible name",
          bool(ar.get("intelRefresh") and ar["intelRefresh"].get("label")),
          ar.get("intelRefresh"))
    scope = probe.get("chatScope") or {}
    tr = scope.get("triggerRect")
    if tr:
        check(f"{prefix}: scope trigger within viewport x",
              tr["left"] >= -1 and tr["right"] <= width + 1, tr)
        check(f"{prefix}: scope trigger no overlap with header title",
              (scope.get("titleRect") or {}).get("right", 0)
              <= tr["left"] + 2 or (scope.get("titleRect") or {}).get("left", width)
              >= tr["right"] - 2,
              {"scope": tr, "title": scope.get("titleRect")})


def run_status_scenarios(pw, browser, scenarios) -> None:
    for vp in VIEWPORTS:
        w, h = vp
        vp_tag = f"{w}x{h}"

        # ── gate_disabled ─────────────────────────────────────────────
        sc = scenarios["gate_disabled"]
        ctx, page, errors, failed = open_page(browser, sc, vp, "#/")
        wait_status_ready(page)
        probe = probe_status(page)
        prefix = f"{vp_tag} status gate_disabled"
        check(f"{prefix}: no console errors", not errors, errors[:5])
        check(f"{prefix}: no page errors", not any(
            e.startswith("pageerror") for e in errors), errors[:5])
        check(f"{prefix}: no failed requests", not failed, failed[:5])
        check(f"{prefix}: sleep result human gate label",
              "Результат: сон выключен для этого чата" in probe["text"]["sleep"],
              probe["text"]["sleep"])
        check(f"{prefix}: sleep result no raw code",
              "gate_disabled" not in probe["text"]["sleep"], probe["text"]["sleep"])
        check(f"{prefix}: beliefs empty reason human gate label",
              "Причина: сон выключен для этого чата"
              in probe["text"]["beliefsReason"],
              probe["text"]["beliefsReason"])
        check(f"{prefix}: beliefs no raw code",
              "gate_disabled" not in probe["text"]["beliefsReason"],
              probe["text"]["beliefsReason"])
        check(f"{prefix}: paradigms last attempt human gate label",
              "сон выключен для этого чата" in probe["text"]["paradigmsReason"],
              probe["text"]["paradigmsReason"])
        check(f"{prefix}: paradigms no raw code",
              "gate_disabled" not in probe["text"]["paradigmsReason"],
              probe["text"]["paradigmsReason"])
        check(f"{prefix}: traits empty reason human gate label",
              "Причина: сон выключен для этого чата"
              in probe["text"]["traitsReason"],
              probe["text"]["traitsReason"])
        check(f"{prefix}: traits no raw code",
              "gate_disabled" not in probe["text"]["traitsReason"],
              probe["text"]["traitsReason"])
        check_status_common(prefix, probe, vp, scenario="gate_disabled")
        record(prefix, probe)

        if w < 768:
            # aria/tab semantics + keyboard ArrowRight navigation
            tabs = probe["tabs"]
            check(f"{prefix}: five tabs rendered", len(tabs) == 5, tabs)
            check(f"{prefix}: active tab aria-selected",
                  any(t["id"] == "facts" and t["ariaSelected"] == "true"
                      for t in tabs), tabs)
            check(f"{prefix}: inactive tab tabindex=-1",
                  all(t["tabIndex"] == -1 for t in tabs if t["id"] != "facts"),
                  tabs)
            page.focus('[data-intel-tab-btn="facts"]')
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(220)
            kbd = page.evaluate("""() => ({
              tab: window.__adminbotVm.statusRibbonTab,
              focus: document.activeElement
                ? document.activeElement.getAttribute('data-intel-tab-btn') : null,
              selected: [...document.querySelectorAll('[data-intel-tab-btn]')]
                .filter(b => b.getAttribute('aria-selected') === 'true')
                .map(b => b.getAttribute('data-intel-tab-btn')),
              section: (document.querySelector('[data-intel-tab]') || {})
                .getAttribute('data-intel-tab'),
              visibleSections: [...document.querySelectorAll('[data-intel-section]')]
                .filter(e => e.getBoundingClientRect().height > 0)
                .map(e => e.getAttribute('data-intel-section')),
            })""")
            check(f"{prefix}: keyboard ArrowRight switches to beliefs",
                  kbd["tab"] == "beliefs" and kbd["focus"] == "beliefs"
                  and kbd["selected"] == ["beliefs"]
                  and kbd["visibleSections"] == ["beliefs"], kbd)
            record(f"{prefix} keyboard-arrow", kbd)
            select_tab(page, "facts")

            for tab, shot_name in (
                ("beliefs", "status-beliefs"),
                ("paradigms", "status-paradigms"),
                ("traits", "status-traits"),
            ):
                select_tab(page, tab)
                pr = probe_status(page)
                check(f"{prefix}: tab {tab} visible section",
                      pr["sections"] and [
                          s["id"] for s in pr["sections"] if s["visible"]
                      ] == [tab],
                      pr["sections"])
                check(f"{prefix}: tab {tab} no page overflow",
                      pr["pageOverflow"] <= 1, pr["pageOverflow"])
                check(f"{prefix}: tab {tab} aria selected",
                      any(t["id"] == tab and t["ariaSelected"] == "true"
                          for t in pr["tabs"]), pr["tabs"])
                geom = check_geom(
                    page, f".ribbon--{tab} .ribbon-empty__reason",
                    f"{prefix} tab {tab}",
                    contains=("сон выключен для этого чата",),
                    excludes=("gate_disabled",))
                record(f"{prefix} tab {tab}", geom)
                if (w == 390 and tab in ("beliefs", "paradigms")) or \
                        (w == 320 and tab == "traits"):
                    scroll_to(page, f".ribbon--{tab}")
                    shot(page, f"{w}-gate-disabled-{shot_name}.png")
            select_tab(page, "facts")

            scroll_to(page, "[data-status-sleep]")
            if w in (320, 390):
                shot(page, f"{w}-gate-disabled-status-sleep.png")
            geom_sleep = page.evaluate(GEOM_JS, "[data-status-sleep]")
            record(f"{prefix} sleep-card", geom_sleep)
            check(f"{prefix}: sleep card inside viewport x",
                  geom_sleep.get("insideViewportX"), geom_sleep)
            check(f"{prefix}: sleep card no overflow",
                  geom_sleep.get("scrollXOverflow", 99) <= 2, geom_sleep)
        else:
            # desktop: all target ribbons visible simultaneously
            for sec in ("beliefs", "paradigms", "traits"):
                geom = check_geom(
                    page, f".ribbon--{sec} .ribbon-empty__reason",
                    f"{prefix} {sec}",
                    contains=("сон выключен для этого чата",),
                    excludes=("gate_disabled",))
                record(f"{prefix} {sec}", geom)
            scroll_to(page, "[data-intel-widget]")
            shot(page, f"{w}-gate-disabled-status-intel.png")
            scroll_to(page, "[data-status-sleep]")
            shot(page, f"{w}-gate-disabled-status-sleep.png")
            geom_sleep = page.evaluate(GEOM_JS, "[data-status-sleep]")
            record(f"{prefix} sleep-card", geom_sleep)
            check(f"{prefix}: sleep card inside viewport x",
                  geom_sleep.get("insideViewportX"), geom_sleep)
            check(f"{prefix}: sleep card no overflow",
                  geom_sleep.get("scrollXOverflow", 99) <= 2, geom_sleep)
        ctx.close()

        # ── gate_disabled module overview + history ───────────────────
        ctx, page, errors, failed = open_page(
            browser, sc, vp, "#/modules/sleep")
        wait_overview_ready(page)
        pr = page.evaluate(OVERVIEW_PROBE_JS)
        prefix = f"{vp_tag} module gate_disabled"
        check(f"{prefix}: no console errors", not errors, errors[:5])
        check(f"{prefix}: no page errors", not any(
            e.startswith("pageerror") for e in errors), errors[:5])
        check(f"{prefix}: overview dream panel present",
              pr["hasDreamPanel"], pr)
        check(f"{prefix}: overview now-line human gate label",
              "сон выключен для этого чата" in pr["nowText"], pr["nowText"])
        check(f"{prefix}: overview primary text no raw gate_disabled",
              "gate_disabled" not in pr["panelText"], pr["panelText"])
        check(f"{prefix}: overview gate_override label",
              "ручной запуск поверх рубильника" in pr["panelText"],
              pr["panelText"])
        check(f"{prefix}: overview no page overflow",
              pr["pageOverflow"] <= 1, pr["pageOverflow"])
        check(f"{prefix}: overview panel no overflow",
              not pr["panel"] or pr["panel"]["scrollW"]
              <= pr["panel"]["clientW"] + 4, pr.get("panel"))
        for idx, row in enumerate(pr["rows"]):
            check(f"{prefix}: overview row {idx} status contained",
                  row["contained"], row)
            sr = row.get("statusRect")
            if sr:
                check(f"{prefix}: overview row {idx} status within viewport x",
                      sr["left"] >= -1 and sr["right"] <= w + 1,
                      {"row": row, "w": w})
        check(f"{prefix}: overview refresh accessible",
              bool(pr.get("refresh") and pr["refresh"].get("label")),
              pr.get("refresh"))
        scope = pr.get("chatScope") or {}
        tr = scope.get("triggerRect")
        if tr:
            check(f"{prefix}: overview scope trigger within viewport x",
                  tr["left"] >= -1 and tr["right"] <= w + 1, tr)
        record(f"{prefix} overview", pr)
        if w == 1280 or w == 390:
            scroll_to(page, "[data-dream-panel]")
            shot(page, f"{w}-gate-disabled-module-overview.png")
        ctx.close()

        ctx, page, errors, failed = open_page(
            browser, sc, vp, "#/modules/sleep/history")
        wait_history_ready(page)
        pr = page.evaluate(HISTORY_PROBE_JS)
        prefix = f"{vp_tag} history gate_disabled"
        check(f"{prefix}: no console errors", not errors, errors[:5])
        check(f"{prefix}: no page errors", not any(
            e.startswith("pageerror") for e in errors), errors[:5])
        check(f"{prefix}: 3 log rows rendered", pr["rowCount"] == 3, pr["rowCount"])
        by_code = {}
        for row in pr["rows"]:
            by_code.setdefault(row["statusCode"], []).append(row)
        check(f"{prefix}: gate_disabled row label",
              by_code.get("gate_disabled")
              and by_code["gate_disabled"][0]["statusText"]
              == "сон выключен для этого чата", by_code.get("gate_disabled"))
        check(f"{prefix}: gate_override row label",
              by_code.get("gate_override")
              and by_code["gate_override"][0]["statusText"]
              == "ручной запуск поверх рубильника", by_code.get("gate_override"))
        check(f"{prefix}: ok row has no failure reason",
              by_code.get("ok") and by_code["ok"][0]["statusText"] == "",
              by_code.get("ok"))
        check(f"{prefix}: primary row text no raw gate_disabled",
              all("gate_disabled" not in r["text"] for r in pr["rows"]),
              [r["text"] for r in pr["rows"]])
        check(f"{prefix}: filter label present and associated",
              bool(pr["filter"] and pr["filter"]["labelText"] == "Статус:"),
              pr.get("filter"))
        check(f"{prefix}: filter option gate_disabled human",
              pr["filter"] and any(
                  o["value"] == "gate_disabled"
                  and o["label"] == "сон выключен для этого чата"
                  for o in pr["filter"]["options"]),
              pr.get("filter"))
        page.select_option("#module-history-filter", "gate_disabled")
        page.wait_for_timeout(200)
        filt = page.evaluate(HISTORY_PROBE_JS)
        check(f"{prefix}: filter gate_disabled narrows rows",
              filt["rowCount"] == 1
              and [r["statusCode"] for r in filt["rows"]]
              == ["gate_disabled"]
              and filt["rows"][0]["statusText"]
              == "сон выключен для этого чата",
              [(r["statusCode"], r["statusText"]) for r in filt["rows"]])
        page.select_option("#module-history-filter", "")
        page.wait_for_timeout(200)
        check(f"{prefix}: history no page overflow",
              pr["pageOverflow"] <= 1, pr["pageOverflow"])
        check(f"{prefix}: history panel no overflow",
              not pr["panel"] or pr["panel"]["scrollW"]
              <= pr["panel"]["clientW"] + 4, pr.get("panel"))
        for row in pr["rows"]:
            check(f"{prefix}: row {row['key']} status inside row",
                  row["statusInsideRow"], row)
            check(f"{prefix}: row {row['key']} no child overlap",
                  not row["childrenOverlap"], row["children"])
            sr = row["statusRect"]
            if sr:
                check(f"{prefix}: row {row['key']} status inside viewport x",
                      sr["left"] >= -1 and sr["right"] <= w + 1,
                      {"row": row, "w": w})
                check(f"{prefix}: row {row['key']} status no x/y clip",
                      sr["scrollW"] <= sr["clientW"] + 2
                      and sr["scrollH"] <= sr["clientH"] + 2, sr)
        check(f"{prefix}: history refresh accessible",
              bool(pr.get("refresh") and pr["refresh"].get("label")),
              pr.get("refresh"))
        record(f"{prefix} history", pr)
        if w in (1280, 320):
            scroll_to(page, "[data-module-history]")
            shot(page, f"{w}-gate-disabled-history.png")
        ctx.close()

        # ── gate_reason (emptyReasonLabel fallback) ───────────────────
        sc = scenarios["gate_reason"]
        ctx, page, errors, failed = open_page(browser, sc, vp, "#/")
        wait_status_ready(page)
        prefix = f"{vp_tag} status gate_reason"
        check(f"{prefix}: no console errors", not errors, errors[:5])
        if w < 768:
            select_tab(page, "paradigms")
        g = check_geom(
            page, ".ribbon--paradigms .ribbon-empty__reason",
            f"{prefix} paradigms fallback",
            contains=("Причина: сон выключен для этого чата",
                      "[flags.deep_sleep_enabled=false (source=global)]"),
            excludes=("gate_disabled",))
        record(f"{prefix} paradigms", g)
        if w < 768:
            select_tab(page, "traits")
        g2 = check_geom(
            page, ".ribbon--traits .ribbon-empty__reason",
            f"{prefix} traits", contains=("сон выключен для этого чата",),
            excludes=("gate_disabled",))
        record(f"{prefix} traits", g2)
        pr = probe_status(page)
        check(f"{prefix}: deep result no false attempt reason",
              "Результат: ещё не выполнялся" in pr["text"]["sleep"],
              pr["text"]["sleep"])
        if w in (1280, 320):
            scroll_to(page, "[data-intel-widget]")
            shot(page, f"{w}-gate-reason-status.png")
        ctx.close()

        # ── budget_skip ───────────────────────────────────────────────
        sc = scenarios["budget_skip"]
        ctx, page, errors, failed = open_page(browser, sc, vp, "#/")
        wait_status_ready(page)
        prefix = f"{vp_tag} status budget_skip"
        check(f"{prefix}: no console errors", not errors, errors[:5])
        pr = probe_status(page)
        check(f"{prefix}: sleep result truthful budget label",
              "Результат: пропущено по бюджету" in pr["text"]["sleep"],
              pr["text"]["sleep"])
        check(f"{prefix}: sleep result not gate label",
              "сон выключен" not in pr["text"]["sleep"], pr["text"]["sleep"])
        check(f"{prefix}: no raw code in sleep text",
              "budget_skip" not in pr["text"]["sleep"]
              and "gate_disabled" not in pr["text"]["sleep"],
              pr["text"]["sleep"])
        check(f"{prefix}: beliefs reason truthful budget label",
              "Причина: пропущено по бюджету" in pr["text"]["beliefsReason"],
              pr["text"]["beliefsReason"])
        check(f"{prefix}: beliefs not gate label",
              "сон выключен" not in pr["text"]["beliefsReason"],
              pr["text"]["beliefsReason"])
        check(f"{prefix}: paradigms last attempt budget label",
              "Последняя попытка: пропущено по бюджету"
              in pr["text"]["paradigmsReason"],
              pr["text"]["paradigmsReason"])
        check(f"{prefix}: traits budget label human",
              "Причина: дневной бюджет фоновых задач исчерпан"
              in pr["text"]["traitsReason"], pr["text"]["traitsReason"])
        check(f"{prefix}: traits not gate label",
              "сон выключен" not in pr["text"]["traitsReason"],
              pr["text"]["traitsReason"])
        check(f"{prefix}: primary reason text has no enum keys",
              all(code not in (pr["text"]["beliefsReason"]
                               + " " + pr["text"]["paradigmsReason"]
                               + " " + pr["text"]["traitsReason"])
                  for code in ("budget_skip", "gate_disabled")),
              pr["text"])
        check_status_common(prefix, pr, vp, scenario="budget_skip")
        record(prefix, pr)
        if w == 1280:
            scroll_to(page, "[data-intel-widget]")
            shot(page, f"{w}-budget-skip-status-intel.png")
            scroll_to(page, "[data-status-sleep]")
            shot(page, f"{w}-budget-skip-status-sleep.png")
        elif w == 390:
            select_tab(page, "paradigms")
            g = check_geom(
                page, ".ribbon--paradigms .ribbon-empty__reason",
                f"{prefix} paradigms",
                contains=("Последняя попытка: пропущено по бюджету",),
                excludes=("budget_skip", "gate_disabled"))
            record(f"{prefix} paradigms", g)
            scroll_to(page, ".ribbon--paradigms")
            shot(page, f"{w}-budget-skip-status-paradigms.png")
        else:
            select_tab(page, "beliefs")
            g = check_geom(
                page, ".ribbon--beliefs .ribbon-empty__reason",
                f"{prefix} beliefs",
                contains=("Причина: пропущено по бюджету",),
                excludes=("budget_skip", "gate_disabled"))
            record(f"{prefix} beliefs", g)
            scroll_to(page, ".ribbon--beliefs")
            shot(page, f"{w}-budget-skip-status-beliefs.png")
        ctx.close()

        ctx, page, errors, failed = open_page(
            browser, sc, vp, "#/modules/sleep")
        wait_overview_ready(page)
        pr = page.evaluate(OVERVIEW_PROBE_JS)
        prefix = f"{vp_tag} module budget_skip"
        check(f"{prefix}: no console errors", not errors, errors[:5])
        check(f"{prefix}: overview now-line budget label",
              "пропущено: дневной лимит" in pr["nowText"], pr["nowText"])
        check(f"{prefix}: overview no raw budget_skip/gate_disabled",
              "budget_skip" not in pr["panelText"]
              and "gate_disabled" not in pr["panelText"], pr["panelText"])
        check(f"{prefix}: overview not gate label",
              "сон выключен" not in pr["panelText"], pr["panelText"])
        check(f"{prefix}: overview no page overflow",
              pr["pageOverflow"] <= 1, pr["pageOverflow"])
        record(f"{prefix} overview", pr)
        if w == 1280:
            scroll_to(page, "[data-dream-panel]")
            shot(page, f"{w}-budget-skip-module-overview.png")
        ctx.close()

        ctx, page, errors, failed = open_page(
            browser, sc, vp, "#/modules/sleep/history")
        wait_history_ready(page)
        pr = page.evaluate(HISTORY_PROBE_JS)
        prefix = f"{vp_tag} history budget_skip"
        check(f"{prefix}: no console errors", not errors, errors[:5])
        check(f"{prefix}: 2 log rows rendered", pr["rowCount"] == 2,
              pr["rowCount"])
        check(f"{prefix}: all rows budget label",
              all(r["statusText"] == "пропущено: дневной лимит"
                  for r in pr["rows"]), [r["statusText"] for r in pr["rows"]])
        check(f"{prefix}: no raw keys in row text",
              all("budget_skip" not in r["text"]
                  and "gate_disabled" not in r["text"] for r in pr["rows"]),
              [r["text"] for r in pr["rows"]])
        check(f"{prefix}: no gate label mislabel",
              all("сон выключен" not in r["statusText"]
                  for r in pr["rows"]), [r["statusText"] for r in pr["rows"]])
        check(f"{prefix}: page no overflow", pr["pageOverflow"] <= 1,
              pr["pageOverflow"])
        record(f"{prefix} history", pr)
        if w in (1280, 320):
            scroll_to(page, "[data-module-history]")
            shot(page, f"{w}-budget-skip-history.png")
        ctx.close()

        # ── legacy_origin ─────────────────────────────────────────────
        sc = scenarios["legacy_origin"]
        ctx, page, errors, failed = open_page(
            browser, sc, vp, "#/modules/sleep/history")
        wait_history_ready(page)
        pr = page.evaluate(HISTORY_PROBE_JS)
        prefix = f"{vp_tag} history legacy_origin"
        check(f"{prefix}: no console errors", not errors, errors[:5])
        check(f"{prefix}: 5 log rows rendered", pr["rowCount"] == 5,
              pr["rowCount"])
        by_key = {r["key"]: r for r in pr["rows"]}
        # data-history-row-key is l.id
        rows_by_status = {}
        for r in pr["rows"]:
            rows_by_status.setdefault(r["statusCode"], []).append(r)
        gate_rows = rows_by_status.get("gate_disabled", [])
        budget_rows = rows_by_status.get("budget_skip", [])
        check(f"{prefix}: gate_disabled row labeled gate",
              len(gate_rows) == 1 and gate_rows[0]["statusText"]
              == "сон выключен для этого чата", gate_rows)
        check(f"{prefix}: budget_skip rows labeled budget",
              len(budget_rows) == 3
              and all(r["statusText"] == "пропущено: дневной лимит"
                      for r in budget_rows), budget_rows)
        check(f"{prefix}: legacy gate-skip row not mislabeled as gate_disabled",
              all(r["statusText"] != "сон выключен для этого чата"
                  for r in budget_rows), budget_rows)
        check(f"{prefix}: primary text no raw enum keys",
              all("budget_skip" not in r["text"]
                  and "gate_disabled" not in r["text"] for r in pr["rows"]),
              [r["text"] for r in pr["rows"]])
        check(f"{prefix}: page no overflow", pr["pageOverflow"] <= 1,
              pr["pageOverflow"])
        for row in pr["rows"]:
            check(f"{prefix}: row {row['key']} status inside row",
                  row["statusInsideRow"], row)
            check(f"{prefix}: row {row['key']} no overlap",
                  not row["childrenOverlap"], row["children"])
            sr = row["statusRect"]
            if sr:
                check(f"{prefix}: row {row['key']} status no clip",
                      sr["scrollW"] <= sr["clientW"] + 2
                      and sr["scrollH"] <= sr["clientH"] + 2, sr)
        # explicit capture of legacy-origin rendering fact
        legacy_capture = {
            "rows": [{"key": r["key"], "statusCode": r["statusCode"],
                      "statusText": r["statusText"], "text": r["text"]}
                     for r in pr["rows"]],
            "legacy_origin_exposed_by_row": any(
                "legacy" in r["text"].lower() or "историч" in r["text"].lower()
                for r in pr["rows"]),
        }
        record(f"{prefix} legacy-origin-capture", legacy_capture)
        record(f"{prefix} history", pr)
        if w in (1280, 320):
            scroll_to(page, "[data-module-history]")
            shot(page, f"{w}-legacy-origin-history.png")
        ctx.close()

        # ── all_statuses / long values ────────────────────────────────
        sc = scenarios["all_statuses"]
        ctx, page, errors, failed = open_page(
            browser, sc, vp, "#/modules/sleep/history")
        wait_history_ready(page)
        pr = page.evaluate(HISTORY_PROBE_JS)
        prefix = f"{vp_tag} history all_statuses"
        check(f"{prefix}: no console errors", not errors, errors[:5])
        check(f"{prefix}: 16 log rows rendered", pr["rowCount"] == 16,
              pr["rowCount"])
        seen_codes = [r["statusCode"] for r in pr["rows"]]
        check(f"{prefix}: all expected statuses present",
              set(seen_codes) == set(EXPECTED_STATUS_LABELS),
              sorted(set(seen_codes) ^ set(EXPECTED_STATUS_LABELS)))
        for row in pr["rows"]:
            code = row["statusCode"]
            expected = EXPECTED_STATUS_LABELS.get(code)
            check(f"{prefix}: status {code} label exact",
                  row["statusText"] == expected,
                  {"got": row["statusText"], "expected": expected,
                   "text": row["text"]})
        check(f"{prefix}: unknown status kept raw only",
              next((r["statusText"] for r in pr["rows"]
                    if r["statusCode"] == "some_new_code"), None)
              == "some_new_code",
              [r for r in pr["rows"] if r["statusCode"] == "some_new_code"])
        check(f"{prefix}: primary row text no raw enum keys",
              all(all(code_ not in r["text"] for code_ in
                      ["gate_disabled", "budget_skip", "cluster_deferred",
                       "budget_override", "gate_override", "window_skip",
                       "insufficient_evidence"])
                  for r in pr["rows"]),
              [r["text"] for r in pr["rows"]])
        options = {o["value"]: o["label"] for o in pr["filter"]["options"]}
        check(f"{prefix}: filter gate_disabled label human",
              options.get("gate_disabled") == "сон выключен для этого чата",
              options.get("gate_disabled"))
        check(f"{prefix}: filter budget_skip label human",
              options.get("budget_skip") == "пропущено: дневной лимит",
              options.get("budget_skip"))
        check(f"{prefix}: page no overflow with long title",
              pr["pageOverflow"] <= 1, pr["pageOverflow"])
        check(f"{prefix}: panel no overflow",
              not pr["panel"] or pr["panel"]["scrollW"]
              <= pr["panel"]["clientW"] + 4, pr.get("panel"))
        if w == 320 and pr.get("panel") and pr["panel"]["scrollW"] > pr["panel"]["clientW"] + 4:
            # capture the overflowing child for the residual finding
            pr["overflowing_children"] = page.evaluate("""() => {
              const panel = document.querySelector('[data-module-history]');
              const pr = panel.getBoundingClientRect();
              return [...panel.querySelectorAll('*')].filter((el) => {
                const r = el.getBoundingClientRect();
                return r.width > 0 && (r.right > pr.right + 1 || r.left < pr.left - 1);
              }).map((el) => {
                const r = el.getBoundingClientRect();
                return { tag: el.tagName, cls: String(el.className || ''),
                  text: (el.innerText || '').replace(/\\s+/g, ' ').slice(0, 120),
                  left: r.left, right: r.right, w: r.width,
                  scrollW: el.scrollWidth, clientW: el.clientWidth };
              });
            }""")
        for row in pr["rows"]:
            check(f"{prefix}: row {row['key']} status inside row",
                  row["statusInsideRow"], row)
            check(f"{prefix}: row {row['key']} no child overlap",
                  not row["childrenOverlap"], row["children"])
            sr = row["statusRect"]
            if sr:
                check(f"{prefix}: row {row['key']} status in viewport x",
                      sr["left"] >= -1 and sr["right"] <= w + 1,
                      {"row": row, "w": w})
                check(f"{prefix}: row {row['key']} status no clip",
                      sr["scrollW"] <= sr["clientW"] + 2
                      and sr["scrollH"] <= sr["clientH"] + 2, sr)
        record(f"{prefix} history", pr)
        scroll_to(page, "[data-module-history]")
        shot(page, f"{w}-all-statuses-history.png")
        if w == 320:
            scroll_to(page, "[data-module-history-filter]")
            shot(page, f"{w}-all-statuses-history-filter.png")
        ctx.close()

        ctx, page, errors, failed = open_page(
            browser, sc, vp, "#/modules/sleep")
        wait_overview_ready(page)
        pr = page.evaluate(OVERVIEW_PROBE_JS)
        prefix = f"{vp_tag} module all_statuses"
        check(f"{prefix}: no console errors", not errors, errors[:5])
        check(f"{prefix}: overview now gate label",
              "сон выключен для этого чата" in pr["nowText"], pr["nowText"])
        check(f"{prefix}: overview no raw keys in now-line",
              "gate_disabled" not in pr["nowText"], pr["nowText"])
        check(f"{prefix}: page no overflow with long chat title",
              pr["pageOverflow"] <= 1, pr["pageOverflow"])
        tr = (pr.get("chatScope") or {}).get("triggerRect")
        if tr:
            check(f"{prefix}: long title scope trigger within viewport x",
                  tr["left"] >= -1 and tr["right"] <= w + 1, tr)
        record(f"{prefix} overview", pr)
        if w in (1280, 320):
            scroll_to(page, "[data-dream-panel]")
            shot(page, f"{w}-all-statuses-module-overview.png")
        ctx.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", default="/tmp/opencode/sys-dream-budgets-off-visual/meta.json")
    ap.add_argument("--out", default=str(EVIDENCE))
    args = ap.parse_args()
    meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))
    scenarios = {}
    for name, item in meta["scenarios"].items():
        scenarios[name] = {"base": f"http://127.0.0.1:{item['port']}"}
    started = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            run_status_scenarios(pw, browser, scenarios)
        finally:
            browser.close()
    failed = [c for c in CHECKS if not c["ok"]]
    summary = {
        "tool": "Playwright Chromium (local isolated stand)",
        "candidate": meta.get("candidate"),
        "started_at": started,
        "finished_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "total": len(CHECKS),
        "passed": len(CHECKS) - len(failed),
        "failed": len(failed),
        "failures": failed,
        "checks": CHECKS,
        "screenshots": CAPTURES.get("screenshots", []),
    }
    out_dir = Path(args.out)
    (out_dir / "json").mkdir(parents=True, exist_ok=True)
    (out_dir / "raw").mkdir(parents=True, exist_ok=True)
    (out_dir / "checks").mkdir(parents=True, exist_ok=True)
    (out_dir / "json" / "playwright_checks.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "json" / "playwright_captures.json").write_text(
        json.dumps(RAW_STATES, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Playwright Chromium rendered checks",
        "# tool: Playwright Chromium; stand: local isolated HTTP stand "
        "(real candidate web/index.html + web/app.js + web/static; API/PG/Telegram simulated)",
        f"# candidate: {meta.get('candidate')}",
        f"# started: {started}",
        f"PLAYWRIGHT_DONE total={summary['total']} passed={summary['passed']} failed={summary['failed']}",
    ]
    for f in failed[:50]:
        lines.append(f"FAIL {f['check']}: {str(f['detail'])[:300]}")
    (out_dir / "checks" / "playwright.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:8]))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
