"""Independent MCP Browser Use (browser_exec) rendered checks.

Executed inside the Browser Use MCP server's own Chromium (not Playwright),
via a dedicated CDP tab/session created by this script so parallel sessions
cannot switch it.  Candidate 9c8c3b0cef549394ef7dd810a56a2fd282f51055;
synthetic API fixtures served by the isolated local stand.

Run inside browser_exec:
    import os
    os.environ['BU_META'] = '/tmp/opencode/sys-dream-budgets-off-visual/meta.json'
    os.environ['BU_OUT'] = '<worktree>/evidence/sys-dream-budgets-off-visual'
    exec(open('<...>/scripts/browseruse_checks.py').read())
"""
from __future__ import annotations

import base64
import datetime
import json
import os
import time
from pathlib import Path

META_PATH = Path(os.environ.get(
    "BU_META", "/tmp/opencode/sys-dream-budgets-off-visual/meta.json"))
OUT = Path(os.environ.get(
    "BU_OUT",
    "/scratch/worktrees/b09e23f3a1543f6e/SYS-DREAM-BUDGETS-OFF-VISUAL"
    "/evidence/sys-dream-budgets-off-visual"))
PNG = OUT / "png"
JSON_DIR = OUT / "json"
CHECKS_DIR = OUT / "checks"
for p in (PNG, JSON_DIR, CHECKS_DIR):
    p.mkdir(parents=True, exist_ok=True)

META = json.loads(META_PATH.read_text(encoding="utf-8"))
SCENARIOS = {
    name: {"base": f"http://127.0.0.1:{item['port']}"}
    for name, item in META["scenarios"].items()
}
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
SHOTS: list[dict] = []
N = 0

TMA_JS = r"""
try {
  sessionStorage.setItem('adminbot.initData',
    'user=%7B%22id%22%3A5885953495%7D&hash=audit');
} catch (e) {}
window.__buErrors = [];
window.addEventListener('error', function (e) {
  try { window.__buErrors.push('error: ' + (e.message || e.error)); } catch (_) {}
});
window.addEventListener('unhandledrejection', function (e) {
  try { window.__buErrors.push('rejection: ' + (e.reason && e.reason.message
    ? e.reason.message : String(e.reason))); } catch (_) {}
});
var _ce = console.error;
console.error = function () {
  try { window.__buErrors.push('console.error: ' + Array.prototype.map.call(
    arguments, String).join(' ').slice(0, 300)); } catch (_) {}
  return _ce.apply(console, arguments);
};
window.Telegram = { WebApp: {
  initData: 'user=%7B%22id%22%3A5885953495%7D&hash=audit',
  initDataUnsafe: { user: { id: 5885953495, first_name: 'Audit' } },
  themeParams: {}, colorScheme: 'dark',
  get viewportStableHeight() { return window.innerHeight || 800; },
  safeAreaInset: { top: 0, bottom: 0, left: 0, right: 0 },
  contentSafeAreaInset: { top: 0, bottom: 0, left: 0, right: 0 },
  ready() {}, expand() {}, setHeaderColor() {}, setBackgroundColor() {},
  setBottomBarColor() {}, isExpanded: true, onEvent() {}, offEvent() {},
  BackButton: { show() {}, hide() {}, onClick() {}, offClick() {} },
} };
"""


def norm(v) -> str:
    return " ".join(str(v or "").split())


def check(name: str, cond: bool, detail=None) -> bool:
    ok = bool(cond)
    CHECKS.append({"check": name, "ok": ok,
                   "detail": None if ok else detail})
    return ok


def record(prefix: str, value) -> None:
    CAPTURES[prefix] = value


class Tab:
    def __init__(self):
        res = cdp("Target.createTarget", url="about:blank")
        self.tid = res["targetId"]
        att = cdp("Target.attachToTarget", targetId=self.tid, flatten=True)
        self.sid = att["sessionId"]
        cdp("Page.enable", session_id=self.sid)
        cdp("Runtime.enable", session_id=self.sid)
        cdp("Page.addScriptToEvaluateOnNewDocument", source=TMA_JS,
            session_id=self.sid)
        self.width = 1280
        self.height = 900

    def close(self):
        try:
            cdp("Target.closeTarget", targetId=self.tid)
        except Exception:
            pass

    def viewport(self, w: int, h: int):
        self.width, self.height = w, h
        cdp("Emulation.setDeviceMetricsOverride", width=w, height=h,
            deviceScaleFactor=1, mobile=(w < 768), screenWidth=w,
            screenHeight=h, session_id=self.sid)
        time.sleep(0.12)

    def eval(self, expression: str, await_promise: bool = False):
        res = cdp("Runtime.evaluate", expression=expression,
                  returnByValue=True, awaitPromise=await_promise,
                  session_id=self.sid)
        if "exceptionDetails" in res:
            raise RuntimeError(
                f"JS error: {res['exceptionDetails'].get('text')} | "
                f"{str(res['exceptionDetails'].get('exception'))[:300]}")
        return res.get("result", {}).get("value")

    def wait_js(self, expression: str, timeout: float = 15.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if self.eval(f"!!({expression})"):
                    return True
            except Exception:
                pass
            time.sleep(0.12)
        return False

    def navigate(self, base: str, route: str):
        global N
        N += 1
        url = f"{base}/web/index.html?bu={N}{route}"
        cdp("Page.navigate", url=url, session_id=self.sid)
        self.wait_js("document.readyState === 'complete'", 15.0)
        self.wait_js("!!document.querySelector('.app-shell')", 15.0)
        time.sleep(0.2)

    def wait_status(self):
        self.wait_js("""(() => {
          const vm = window.__adminbotVm;
          return !!(vm && vm.me && vm.cognition && vm.cognition.generated_at
            && vm.cognitionParadigmsReason != null
            && vm.cognitionTraitsReason != null
            && document.querySelector('[data-status-sleep]')
            && document.querySelector('[data-intel-widget]'));
        })()""", 15.0)
        time.sleep(0.35)

    def wait_overview(self):
        self.wait_js("""(() => {
          const vm = window.__adminbotVm;
          return !!(vm && vm.workspaceModule && vm.workspaceModule.id === 'mod_sleep'
            && vm.workspaceTab === 'overview'
            && document.querySelectorAll('[data-overview-history-row]').length > 0);
        })()""", 15.0)
        time.sleep(0.25)

    def wait_history(self):
        self.wait_js("""(() => {
          const vm = window.__adminbotVm;
          return !!(vm && vm.workspaceModule && vm.workspaceModule.id === 'mod_sleep'
            && vm.workspaceTab === 'history'
            && document.querySelectorAll('[data-module-history-row]').length > 0);
        })()""", 15.0)
        time.sleep(0.25)

    def scroll_selector(self, sel: str):
        self.eval(
            "((sel) => { const el = document.querySelector(sel);"
            " if (el) el.scrollIntoView({block: 'center', inline: 'nearest'});"
            " return true; })(" + json.dumps(sel) + ")")
        time.sleep(0.22)

    def shot(self, name: str):
        stem = name[:-4] if name.endswith(".png") else name
        path = PNG / f"browseruse-{stem}.png"
        res = cdp("Page.captureScreenshot", format="png",
                  session_id=self.sid)
        data = res.get("data") or res.get("result", {}).get("data")
        if not data:
            check(f"browseruse screenshot {path.name}", False, res)
            return
        path.write_bytes(base64.b64decode(data))
        SHOTS.append({"name": path.name, "bytes": path.stat().st_size})

    def mouse_click_selector(self, sel: str):
        box = self.eval("""((sel) => {
          const el = document.querySelector(sel);
          if (!el) return null;
          el.scrollIntoView({block: 'center', inline: 'nearest'});
          const r = el.getBoundingClientRect();
          return {x: r.left + r.width / 2, y: r.top + r.height / 2,
                  w: r.width, h: r.height};
        })(""" + json.dumps(sel) + ")")
        if not box or box["w"] <= 0 or box["h"] <= 0:
            raise RuntimeError(f"click target missing: {sel} {box}")
        time.sleep(0.12)
        for typ in ("mousePressed", "mouseReleased"):
            cdp("Input.dispatchMouseEvent", type=typ, x=box["x"], y=box["y"],
                button="left", clickCount=1, session_id=self.sid)
        time.sleep(0.18)

    def key(self, key: str, code: str, vk: int):
        for typ in ("keyDown", "keyUp"):
            cdp("Input.dispatchKeyEvent", type=typ, key=key, code=code,
                windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk,
                session_id=self.sid)
        time.sleep(0.18)

    def select_option(self, sel: str, value: str):
        self.eval("""((sel, val) => {
          const el = document.querySelector(sel);
          if (!el) return false;
          el.value = val;
          el.dispatchEvent(new Event('change', {bubbles: true}));
          el.dispatchEvent(new Event('input', {bubbles: true}));
          return true;
        })(""" + json.dumps(sel) + ", " + json.dumps(value) + ")")
        time.sleep(0.22)

    def errors(self):
        raw = self.eval("JSON.stringify(window.__buErrors || [])")
        try:
            return json.loads(raw or "[]")
        except Exception:
            return [str(raw)]


GEOM_JS = r"""((sel) => {
  const el = document.querySelector(sel);
  if (!el) return { exists: false, sel };
  const r = el.getBoundingClientRect();
  const st = getComputedStyle(el);
  const parent = el.parentElement;
  const pr = parent ? parent.getBoundingClientRect() : null;
  const cx = Math.min(Math.max(r.left + r.width / 2, 1), window.innerWidth - 1);
  const cy = Math.min(Math.max(r.top + r.height / 2, 1), window.innerHeight - 1);
  const h = document.elementFromPoint(cx, cy);
  return {
    exists: true, sel,
    text: (el.innerText || '').replace(/\s+/g, ' ').trim(),
    visible: r.width > 0 && r.height > 0 && st.display !== 'none'
      && st.visibility !== 'hidden' && parseFloat(st.opacity || '1') > 0.01,
    rect: { left: r.left, right: r.right, top: r.top, bottom: r.bottom,
            w: r.width, h: r.height },
    innerWidth: window.innerWidth,
    pageOverflow: document.documentElement.scrollWidth - window.innerWidth,
    scrollXOverflow: el.scrollWidth - el.clientWidth,
    scrollYOverflow: el.scrollHeight - el.clientHeight,
    fontSize: st.fontSize, color: st.color,
    insideParent: !pr || (r.left >= pr.left - 2 && r.right <= pr.right + 2
      && r.top >= pr.top - 2 && r.bottom <= pr.bottom + 2),
    insideViewportX: r.left >= -1 && r.right <= window.innerWidth + 1,
    covered: h ? !el.contains(h) : false,
  };
})("""

STATUS_PROBE = r"""(() => {
  const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  const vm = window.__adminbotVm || {};
  const txt = (sel) => norm((document.querySelector(sel) || {}).innerText || '');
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
    statusRibbonTab: vm.statusRibbonTab,
    activeTab: vm.activeTab,
    tabs: [...document.querySelectorAll('[data-intel-tab-btn]')].map((b) => {
      const r = b.getBoundingClientRect();
      return { id: b.getAttribute('data-intel-tab-btn'), text: norm(b.innerText),
               role: b.getAttribute('role'), ariaSelected: b.getAttribute('aria-selected'),
               tabIndex: b.tabIndex, visible: r.width > 0 && r.height > 0 };
    }),
    sections: [...document.querySelectorAll('[data-intel-section]')].map((el) => {
      const r = el.getBoundingClientRect();
      return { id: el.getAttribute('data-intel-section'),
               visible: r.width > 0 && r.height > 0 };
    }),
    tablist: (() => {
      const el = document.querySelector('[data-intel-switcher]');
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { role: el.getAttribute('role'), ariaLabel: el.getAttribute('aria-label'),
               display: getComputedStyle(el).display,
               visible: r.width > 0 && r.height > 0 };
    })(),
    text: {
      sleep: txt('[data-status-sleep]'),
      beliefsReason: txt('.ribbon--beliefs .ribbon-empty__reason'),
      paradigmsReason: txt('.ribbon--paradigms .ribbon-empty__reason'),
      traitsReason: txt('.ribbon--traits .ribbon-empty__reason'),
    },
    rects: {
      intel: rectOf('[data-intel-widget]'),
      sleep: rectOf('[data-status-sleep]'),
    },
    aria: {
      sleepRefresh: (() => {
        const b = document.querySelector('[data-status-sleep] button');
        return b ? b.getAttribute('aria-label') : null;
      })(),
      intelRefresh: (() => {
        const b = document.querySelector('[data-intel-widget] button');
        return b ? b.getAttribute('aria-label') : null;
      })(),
    },
    scope: {
      triggerText: txt('.scope-trigger'),
      triggerRect: rectOf('.scope-trigger'),
    },
  };
})()"""

HISTORY_PROBE = r"""(() => {
  const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  const rows = [...document.querySelectorAll('[data-module-history-row]')].map((r) => {
    const stEl = r.querySelector('.module-history__status');
    const sr = stEl ? stEl.getBoundingClientRect() : null;
    const rr = r.getBoundingClientRect();
    const children = [...r.children].map((ch) => {
      const cr = ch.getBoundingClientRect();
      return { left: cr.left, right: cr.right, top: cr.top, bottom: cr.bottom };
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
      key: r.getAttribute('data-history-row-key'),
      statusCode: r.getAttribute('data-history-status'),
      text: norm(r.innerText),
      statusText: norm(stEl ? stEl.innerText : ''),
      visible: rr.width > 0 && rr.height > 0,
      statusInsideRow: sr ? (sr.left >= rr.left - 2 && sr.right <= rr.right + 2
        && sr.top >= rr.top - 2 && sr.bottom <= rr.bottom + 2) : null,
      statusRect: sr ? { left: sr.left, right: sr.right, top: sr.top,
                         bottom: sr.bottom, w: sr.width, h: sr.height,
                         scrollW: stEl.scrollWidth, clientW: stEl.clientWidth,
                         scrollH: stEl.scrollHeight, clientH: stEl.clientHeight } : null,
      childrenOverlap: overlap,
    };
  });
  const filter = document.querySelector('#module-history-filter');
  const label = document.querySelector('label[for="module-history-filter"]');
  const panel = document.querySelector('[data-module-history]');
  const pr = panel ? panel.getBoundingClientRect() : null;
  return {
    viewport: { w: window.innerWidth, h: window.innerHeight },
    pageOverflow: document.documentElement.scrollWidth - window.innerWidth,
    rowCount: rows.length, rows,
    filter: filter ? {
      value: filter.value,
      labelText: label ? norm(label.innerText) : '',
      options: [...filter.options].map((o) => ({ value: o.value,
                                                label: norm(o.textContent) })),
    } : null,
    panel: pr ? { left: pr.left, right: pr.right, top: pr.top, bottom: pr.bottom,
                  scrollW: panel.scrollWidth, clientW: panel.clientWidth } : null,
    refresh: (() => {
      const b = panel ? panel.querySelector('button[aria-label]') : null;
      return b ? b.getAttribute('aria-label') : null;
    })(),
  };
})()"""

OVERVIEW_PROBE = r"""(() => {
  const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  const panel = document.querySelector('[data-dream-panel]');
  const rows = [...document.querySelectorAll('[data-overview-history-row]')].map((r) => {
    const rr = r.getBoundingClientRect();
    const st = r.querySelector('.module-history__status');
    const sr = st ? st.getBoundingClientRect() : null;
    return { key: r.getAttribute('data-history-row-key'),
             text: norm(r.innerText), statusText: norm(st ? st.innerText : ''),
             contained: sr ? (sr.left >= rr.left - 2 && sr.right <= rr.right + 2
               && sr.top >= rr.top - 2 && sr.bottom <= rr.bottom + 2) : null };
  });
  const panelRect = panel ? panel.getBoundingClientRect() : null;
  const scopeEl = document.querySelector('.scope-trigger');
  const scopeRect = scopeEl ? scopeEl.getBoundingClientRect() : null;
  return {
    viewport: { w: window.innerWidth, h: window.innerHeight },
    pageOverflow: document.documentElement.scrollWidth - window.innerWidth,
    hasDreamPanel: !!panel,
    panelText: panel ? norm(panel.innerText) : '',
    nowText: norm((document.querySelector('[data-overview-history-now]') || {}).innerText || ''),
    rows,
    panel: panelRect ? { left: panelRect.left, right: panelRect.right,
                         top: panelRect.top, bottom: panelRect.bottom,
                         scrollW: panel.scrollWidth, clientW: panel.clientWidth } : null,
    scope: scopeRect ? { left: scopeRect.left, right: scopeRect.right } : null,
    refresh: (() => {
      const b = panel ? panel.querySelector('button[aria-label]') : null;
      return b ? b.getAttribute('aria-label') : null;
    })(),
  };
})()"""


def check_geom(tab: Tab, sel: str, prefix: str, contains=(), excludes=()) -> dict:
    tab.scroll_selector(sel)
    g = tab.eval(GEOM_JS + json.dumps(sel) + ")")
    check(f"{prefix}: element exists", g.get("exists"), g)
    if not g.get("exists"):
        return g
    text = g.get("text", "")
    check(f"{prefix}: visible", g.get("visible"), g)
    check(f"{prefix}: inside parent", g.get("insideParent"), g)
    check(f"{prefix}: inside viewport x", g.get("insideViewportX"), g)
    check(f"{prefix}: no page overflow", g.get("pageOverflow", 99) <= 1, g)
    check(f"{prefix}: no x/y clip", g.get("scrollXOverflow", 99) <= 2
          and g.get("scrollYOverflow", 99) <= 2, g)
    check(f"{prefix}: not covered", not g.get("covered"), g)
    for needle in contains:
        check(f"{prefix}: contains {needle!r}", needle in text, text)
    for needle in excludes:
        check(f"{prefix}: excludes {needle!r}", needle not in text, text)
    try:
        size = float(str(g.get("fontSize", "0")).replace("px", ""))
    except Exception:
        size = 0
    check(f"{prefix}: readable font >= 10px", size >= 10, g.get("fontSize"))
    check(f"{prefix}: text color opaque",
          str(g.get("color", "")) and "rgba(0, 0, 0, 0)" not in str(g.get("color")),
          g.get("color"))
    return g


def run_all():
    tab = Tab()
    try:
        for vp in VIEWPORTS:
            w, h = vp
            vp_tag = f"{w}x{h}"
            tab.viewport(w, h)

            # gate_disabled status
            sc = SCENARIOS["gate_disabled"]
            tab.navigate(sc["base"], "#/")
            tab.wait_status()
            probe = tab.eval(STATUS_PROBE)
            prefix = f"{vp_tag} status gate_disabled"
            errs = tab.errors()
            check(f"{prefix}: no console/page errors", not errs, errs[:5])
            check(f"{prefix}: sleep result gate label",
                  "Результат: сон выключен для этого чата" in probe["text"]["sleep"],
                  probe["text"]["sleep"])
            check(f"{prefix}: sleep no raw gate_disabled",
                  "gate_disabled" not in probe["text"]["sleep"],
                  probe["text"]["sleep"])
            check(f"{prefix}: beliefs reason gate label",
                  "Причина: сон выключен для этого чата"
                  in probe["text"]["beliefsReason"],
                  probe["text"]["beliefsReason"])
            check(f"{prefix}: beliefs no raw gate_disabled",
                  "gate_disabled" not in probe["text"]["beliefsReason"],
                  probe["text"]["beliefsReason"])
            check(f"{prefix}: paradigms reason gate label",
                  "сон выключен для этого чата" in probe["text"]["paradigmsReason"],
                  probe["text"]["paradigmsReason"])
            check(f"{prefix}: paradigms no raw gate_disabled",
                  "gate_disabled" not in probe["text"]["paradigmsReason"],
                  probe["text"]["paradigmsReason"])
            check(f"{prefix}: traits reason gate label",
                  "Причина: сон выключен для этого чата"
                  in probe["text"]["traitsReason"],
                  probe["text"]["traitsReason"])
            check(f"{prefix}: traits no raw gate_disabled",
                  "gate_disabled" not in probe["text"]["traitsReason"],
                  probe["text"]["traitsReason"])
            check(f"{prefix}: no page overflow", probe["pageOverflow"] <= 1,
                  probe["pageOverflow"])
            check(f"{prefix}: refresh aria names",
                  bool(probe["aria"]["sleepRefresh"])
                  and bool(probe["aria"]["intelRefresh"]), probe["aria"])
            if w < 768:
                check(f"{prefix}: mobile tabs visible",
                      probe["tablist"] and probe["tablist"]["visible"]
                      and probe["tablist"]["display"] != "none",
                      probe["tablist"])
                check(f"{prefix}: active tab aria-selected",
                      any(t["id"] == "facts" and t["ariaSelected"] == "true"
                          for t in probe["tabs"]), probe["tabs"])
                tab.mouse_click_selector('[data-intel-tab-btn="facts"]')
                tab.key("ArrowRight", "ArrowRight", 39)
                kbd = tab.eval("""(() => ({
                  tab: window.__adminbotVm.statusRibbonTab,
                  focus: document.activeElement
                    ? document.activeElement.getAttribute('data-intel-tab-btn') : null,
                  visibleSections: [...document.querySelectorAll('[data-intel-section]')]
                    .filter(e => e.getBoundingClientRect().height > 0)
                    .map(e => e.getAttribute('data-intel-section')),
                }))()""")
                check(f"{prefix}: keyboard ArrowRight switches to beliefs",
                      kbd["tab"] == "beliefs" and kbd["focus"] == "beliefs"
                      and kbd["visibleSections"] == ["beliefs"], kbd)
                record(f"{prefix} keyboard-arrow", kbd)
                tab.mouse_click_selector('[data-intel-tab-btn="facts"]')
                for t_id, shot_name in (("beliefs", "status-beliefs"),
                                        ("paradigms", "status-paradigms"),
                                        ("traits", "status-traits")):
                    tab.mouse_click_selector(f'[data-intel-tab-btn="{t_id}"]')
                    pr = tab.eval(STATUS_PROBE)
                    check(f"{prefix}: tab {t_id} visible alone",
                          [s["id"] for s in pr["sections"] if s["visible"]] == [t_id],
                          pr["sections"])
                    check(f"{prefix}: tab {t_id} no page overflow",
                          pr["pageOverflow"] <= 1, pr["pageOverflow"])
                    check(f"{prefix}: tab {t_id} aria-selected",
                          any(t["id"] == t_id and t["ariaSelected"] == "true"
                              for t in pr["tabs"]), pr["tabs"])
                    g = check_geom(
                        tab, f".ribbon--{t_id} .ribbon-empty__reason",
                        f"{prefix} tab {t_id}",
                        contains=("сон выключен для этого чата",),
                        excludes=("gate_disabled",))
                    record(f"{prefix} tab {t_id}", g)
                    if (w == 390 and t_id in ("beliefs", "paradigms")) or \
                            (w == 320 and t_id == "traits"):
                        tab.scroll_selector(f".ribbon--{t_id}")
                        tab.shot(f"{w}-gate-disabled-{shot_name}.png")
                tab.mouse_click_selector('[data-intel-tab-btn="facts"]')
                tab.scroll_selector("[data-status-sleep]")
                if w in (320, 390):
                    tab.shot(f"{w}-gate-disabled-status-sleep.png")
                gs = tab.eval(GEOM_JS + json.dumps("[data-status-sleep]") + ")")
                record(f"{prefix} sleep-card", gs)
                check(f"{prefix}: sleep card no overflow",
                      gs.get("scrollXOverflow", 99) <= 2, gs)
            else:
                check(f"{prefix}: desktop tabs hidden",
                      not probe["tablist"] or probe["tablist"]["display"] == "none",
                      probe["tablist"])
                for sec in ("beliefs", "paradigms", "traits"):
                    g = check_geom(
                        tab, f".ribbon--{sec} .ribbon-empty__reason",
                        f"{prefix} {sec}",
                        contains=("сон выключен для этого чата",),
                        excludes=("gate_disabled",))
                    record(f"{prefix} {sec}", g)
                tab.scroll_selector("[data-intel-widget]")
                tab.shot(f"{w}-gate-disabled-status-intel.png")
                tab.scroll_selector("[data-status-sleep]")
                tab.shot(f"{w}-gate-disabled-status-sleep.png")
                gs = tab.eval(GEOM_JS + json.dumps("[data-status-sleep]") + ")")
                record(f"{prefix} sleep-card", gs)
            record(prefix, probe)

            # gate_disabled module overview + history
            tab.navigate(sc["base"], "#/modules/sleep")
            tab.wait_overview()
            pr = tab.eval(OVERVIEW_PROBE)
            prefix = f"{vp_tag} module gate_disabled"
            check(f"{prefix}: no console/page errors", not tab.errors(),
                  tab.errors()[:5])
            check(f"{prefix}: dream panel present", pr["hasDreamPanel"], pr)
            check(f"{prefix}: now-line gate label",
                  "сон выключен для этого чата" in pr["nowText"], pr["nowText"])
            check(f"{prefix}: primary text no raw gate_disabled",
                  "gate_disabled" not in pr["panelText"], pr["panelText"])
            check(f"{prefix}: gate_override label visible",
                  "ручной запуск поверх рубильника" in pr["panelText"],
                  pr["panelText"])
            check(f"{prefix}: no page/panel overflow",
                  pr["pageOverflow"] <= 1 and (
                      not pr["panel"] or pr["panel"]["scrollW"]
                      <= pr["panel"]["clientW"] + 4), pr)
            for idx, row in enumerate(pr["rows"]):
                check(f"{prefix}: overview row {idx} contained",
                      row["contained"], row)
            check(f"{prefix}: overview refresh aria", bool(pr["refresh"]),
                  pr["refresh"])
            record(f"{prefix} overview", pr)
            if w in (1280, 390):
                tab.scroll_selector("[data-dream-panel]")
                tab.shot(f"{w}-gate-disabled-module-overview.png")

            tab.navigate(sc["base"], "#/modules/sleep/history")
            tab.wait_history()
            pr = tab.eval(HISTORY_PROBE)
            prefix = f"{vp_tag} history gate_disabled"
            check(f"{prefix}: no console/page errors", not tab.errors(),
                  tab.errors()[:5])
            check(f"{prefix}: 3 rows", pr["rowCount"] == 3, pr["rowCount"])
            by_code = {}
            for r in pr["rows"]:
                by_code.setdefault(r["statusCode"], []).append(r)
            check(f"{prefix}: gate_disabled row label",
                  by_code.get("gate_disabled") and
                  by_code["gate_disabled"][0]["statusText"]
                  == "сон выключен для этого чата", by_code)
            check(f"{prefix}: gate_override row label",
                  by_code.get("gate_override") and
                  by_code["gate_override"][0]["statusText"]
                  == "ручной запуск поверх рубильника", by_code)
            check(f"{prefix}: ok row empty status reason",
                  by_code.get("ok") and by_code["ok"][0]["statusText"] == "",
                  by_code.get("ok"))
            check(f"{prefix}: primary text no raw gate_disabled",
                  all("gate_disabled" not in r["text"] for r in pr["rows"]),
                  [r["text"] for r in pr["rows"]])
            check(f"{prefix}: filter label associated",
                  pr["filter"] and pr["filter"]["labelText"] == "Статус:",
                  pr.get("filter"))
            check(f"{prefix}: filter gate_disabled option human",
                  pr["filter"] and any(
                      o["value"] == "gate_disabled"
                      and o["label"] == "сон выключен для этого чата"
                      for o in pr["filter"]["options"]), pr.get("filter"))
            tab.select_option("#module-history-filter", "gate_disabled")
            filt = tab.eval(HISTORY_PROBE)
            check(f"{prefix}: filter narrows to gate_disabled",
                  filt["rowCount"] == 1
                  and filt["rows"][0]["statusCode"] == "gate_disabled"
                  and filt["rows"][0]["statusText"]
                  == "сон выключен для этого чата", filt["rows"])
            tab.select_option("#module-history-filter", "")
            check(f"{prefix}: no page/panel overflow",
                  pr["pageOverflow"] <= 1 and (
                      not pr["panel"] or pr["panel"]["scrollW"]
                      <= pr["panel"]["clientW"] + 4), pr)
            for row in pr["rows"]:
                check(f"{prefix}: row {row['key']} inside/no overlap",
                      row["statusInsideRow"] and not row["childrenOverlap"], row)
                sr = row["statusRect"]
                if sr:
                    check(f"{prefix}: row {row['key']} no clip",
                          sr["scrollW"] <= sr["clientW"] + 2
                          and sr["scrollH"] <= sr["clientH"] + 2, sr)
            check(f"{prefix}: history refresh aria", bool(pr["refresh"]),
                  pr["refresh"])
            record(f"{prefix} history", pr)
            if w in (1280, 320):
                tab.scroll_selector("[data-module-history]")
                tab.shot(f"{w}-gate-disabled-history.png")

            # gate_reason
            sc = SCENARIOS["gate_reason"]
            tab.navigate(sc["base"], "#/")
            tab.wait_status()
            prefix = f"{vp_tag} status gate_reason"
            check(f"{prefix}: no console/page errors", not tab.errors(),
                  tab.errors()[:5])
            if w < 768:
                tab.mouse_click_selector('[data-intel-tab-btn="paradigms"]')
            g = check_geom(
                tab, ".ribbon--paradigms .ribbon-empty__reason",
                f"{prefix} paradigms",
                contains=("Причина: сон выключен для этого чата",
                          "[flags.deep_sleep_enabled=false (source=global)]"),
                excludes=("gate_disabled",))
            record(f"{prefix} paradigms", g)
            if w < 768:
                tab.mouse_click_selector('[data-intel-tab-btn="traits"]')
            g2 = check_geom(
                tab, ".ribbon--traits .ribbon-empty__reason",
                f"{prefix} traits", contains=("сон выключен для этого чата",),
                excludes=("gate_disabled",))
            record(f"{prefix} traits", g2)
            if w in (1280, 320):
                tab.scroll_selector("[data-intel-widget]")
                tab.shot(f"{w}-gate-reason-status.png")

            # budget_skip
            sc = SCENARIOS["budget_skip"]
            tab.navigate(sc["base"], "#/")
            tab.wait_status()
            prefix = f"{vp_tag} status budget_skip"
            check(f"{prefix}: no console/page errors", not tab.errors(),
                  tab.errors()[:5])
            pr = tab.eval(STATUS_PROBE)
            check(f"{prefix}: sleep result budget label",
                  "Результат: пропущено по бюджету" in pr["text"]["sleep"],
                  pr["text"]["sleep"])
            check(f"{prefix}: sleep not gate label",
                  "сон выключен" not in pr["text"]["sleep"],
                  pr["text"]["sleep"])
            check(f"{prefix}: beliefs reason budget label",
                  "Причина: пропущено по бюджету" in pr["text"]["beliefsReason"],
                  pr["text"]["beliefsReason"])
            check(f"{prefix}: beliefs not gate label",
                  "сон выключен" not in pr["text"]["beliefsReason"],
                  pr["text"]["beliefsReason"])
            check(f"{prefix}: paradigms budget label",
                  "Последняя попытка: пропущено по бюджету"
                  in pr["text"]["paradigmsReason"], pr["text"]["paradigmsReason"])
            check(f"{prefix}: traits budget reason human",
                  "Причина: дневной бюджет фоновых задач исчерпан"
                  in pr["text"]["traitsReason"], pr["text"]["traitsReason"])
            check(f"{prefix}: traits not gate label",
                  "сон выключен" not in pr["text"]["traitsReason"],
                  pr["text"]["traitsReason"])
            check(f"{prefix}: no enum keys in primary reasons",
                  all(code not in (pr["text"]["beliefsReason"] + " "
                                   + pr["text"]["paradigmsReason"] + " "
                                   + pr["text"]["traitsReason"])
                      for code in ("budget_skip", "gate_disabled")),
                  pr["text"])
            check(f"{prefix}: no page overflow", pr["pageOverflow"] <= 1,
                  pr["pageOverflow"])
            record(prefix, pr)
            if w == 1280:
                tab.scroll_selector("[data-intel-widget]")
                tab.shot(f"{w}-budget-skip-status-intel.png")
                tab.scroll_selector("[data-status-sleep]")
                tab.shot(f"{w}-budget-skip-status-sleep.png")
            elif w == 390:
                tab.mouse_click_selector('[data-intel-tab-btn="paradigms"]')
                g = check_geom(
                    tab, ".ribbon--paradigms .ribbon-empty__reason",
                    f"{prefix} paradigms",
                    contains=("Последняя попытка: пропущено по бюджету",),
                    excludes=("budget_skip", "gate_disabled"))
                record(f"{prefix} paradigms", g)
                tab.scroll_selector(".ribbon--paradigms")
                tab.shot(f"{w}-budget-skip-status-paradigms.png")
            else:
                tab.mouse_click_selector('[data-intel-tab-btn="beliefs"]')
                g = check_geom(
                    tab, ".ribbon--beliefs .ribbon-empty__reason",
                    f"{prefix} beliefs",
                    contains=("Причина: пропущено по бюджету",),
                    excludes=("budget_skip", "gate_disabled"))
                record(f"{prefix} beliefs", g)
                tab.scroll_selector(".ribbon--beliefs")
                tab.shot(f"{w}-budget-skip-status-beliefs.png")

            tab.navigate(sc["base"], "#/modules/sleep")
            tab.wait_overview()
            pr = tab.eval(OVERVIEW_PROBE)
            prefix = f"{vp_tag} module budget_skip"
            check(f"{prefix}: no console/page errors", not tab.errors(),
                  tab.errors()[:5])
            check(f"{prefix}: now-line budget label",
                  "пропущено: дневной лимит" in pr["nowText"], pr["nowText"])
            check(f"{prefix}: no raw keys/not gate label",
                  "budget_skip" not in pr["panelText"]
                  and "gate_disabled" not in pr["panelText"]
                  and "сон выключен" not in pr["panelText"], pr["panelText"])
            check(f"{prefix}: no page overflow", pr["pageOverflow"] <= 1,
                  pr["pageOverflow"])
            record(f"{prefix} overview", pr)
            if w == 1280:
                tab.scroll_selector("[data-dream-panel]")
                tab.shot(f"{w}-budget-skip-module-overview.png")

            tab.navigate(sc["base"], "#/modules/sleep/history")
            tab.wait_history()
            pr = tab.eval(HISTORY_PROBE)
            prefix = f"{vp_tag} history budget_skip"
            check(f"{prefix}: no console/page errors", not tab.errors(),
                  tab.errors()[:5])
            check(f"{prefix}: 2 rows budget label",
                  pr["rowCount"] == 2 and all(
                      r["statusText"] == "пропущено: дневной лимит"
                      for r in pr["rows"]), pr["rows"])
            check(f"{prefix}: no raw keys/gate mislabel",
                  all("budget_skip" not in r["text"]
                      and "gate_disabled" not in r["text"]
                      and "сон выключен" not in r["statusText"]
                      for r in pr["rows"]), pr["rows"])
            check(f"{prefix}: no page overflow", pr["pageOverflow"] <= 1,
                  pr["pageOverflow"])
            record(f"{prefix} history", pr)
            if w in (1280, 320):
                tab.scroll_selector("[data-module-history]")
                tab.shot(f"{w}-budget-skip-history.png")

            # legacy_origin
            sc = SCENARIOS["legacy_origin"]
            tab.navigate(sc["base"], "#/modules/sleep/history")
            tab.wait_history()
            pr = tab.eval(HISTORY_PROBE)
            prefix = f"{vp_tag} history legacy_origin"
            check(f"{prefix}: no console/page errors", not tab.errors(),
                  tab.errors()[:5])
            check(f"{prefix}: 5 rows", pr["rowCount"] == 5, pr["rowCount"])
            by_status = {}
            for r in pr["rows"]:
                by_status.setdefault(r["statusCode"], []).append(r)
            gate_rows = by_status.get("gate_disabled", [])
            budget_rows = by_status.get("budget_skip", [])
            check(f"{prefix}: gate row gate label",
                  len(gate_rows) == 1 and gate_rows[0]["statusText"]
                  == "сон выключен для этого чата", gate_rows)
            check(f"{prefix}: budget rows budget label",
                  len(budget_rows) == 3 and all(
                      r["statusText"] == "пропущено: дневной лимит"
                      for r in budget_rows), budget_rows)
            check(f"{prefix}: legacy row not mislabeled as gate_disabled",
                  all(r["statusText"] != "сон выключен для этого чата"
                      for r in budget_rows), budget_rows)
            check(f"{prefix}: primary text no raw enum keys",
                  all("budget_skip" not in r["text"]
                      and "gate_disabled" not in r["text"]
                      for r in pr["rows"]), [r["text"] for r in pr["rows"]])
            check(f"{prefix}: no page overflow", pr["pageOverflow"] <= 1,
                  pr["pageOverflow"])
            for row in pr["rows"]:
                check(f"{prefix}: row {row['key']} contained/no overlap",
                      row["statusInsideRow"] and not row["childrenOverlap"], row)
                sr = row["statusRect"]
                if sr:
                    check(f"{prefix}: row {row['key']} no clip",
                          sr["scrollW"] <= sr["clientW"] + 2
                          and sr["scrollH"] <= sr["clientH"] + 2, sr)
            record(f"{prefix} legacy-origin-capture", {
                "rows": [{"key": r["key"], "statusCode": r["statusCode"],
                          "statusText": r["statusText"], "text": r["text"]}
                         for r in pr["rows"]],
                "legacy_origin_exposed_by_row": any(
                    "legacy" in r["text"].lower() or "историч" in r["text"].lower()
                    for r in pr["rows"]),
            })
            record(f"{prefix} history", pr)
            if w in (1280, 320):
                tab.scroll_selector("[data-module-history]")
                tab.shot(f"{w}-legacy-origin-history.png")

            # all_statuses / long title
            sc = SCENARIOS["all_statuses"]
            tab.navigate(sc["base"], "#/modules/sleep/history")
            tab.wait_history()
            pr = tab.eval(HISTORY_PROBE)
            prefix = f"{vp_tag} history all_statuses"
            check(f"{prefix}: no console/page errors", not tab.errors(),
                  tab.errors()[:5])
            codes = [r["statusCode"] for r in pr["rows"]]
            check(f"{prefix}: 16 rows all expected statuses",
                  pr["rowCount"] == 16 and set(codes) == set(EXPECTED_STATUS_LABELS),
                  sorted(set(codes) ^ set(EXPECTED_STATUS_LABELS)))
            for row in pr["rows"]:
                expected = EXPECTED_STATUS_LABELS.get(row["statusCode"])
                check(f"{prefix}: status {row['statusCode']} label exact",
                      row["statusText"] == expected,
                      {"got": row["statusText"], "expected": expected})
            check(f"{prefix}: unknown status raw only",
                  next((r["statusText"] for r in pr["rows"]
                        if r["statusCode"] == "some_new_code"), None)
                  == "some_new_code", pr["rows"])
            check(f"{prefix}: primary text no raw enum keys",
                  all(all(k not in r["text"] for k in
                          ["gate_disabled", "budget_skip", "cluster_deferred",
                           "budget_override", "gate_override", "window_skip",
                           "insufficient_evidence"])
                      for r in pr["rows"]), [r["text"] for r in pr["rows"]])
            opts = {o["value"]: o["label"] for o in pr["filter"]["options"]}
            check(f"{prefix}: filter labels human",
                  opts.get("gate_disabled") == "сон выключен для этого чата"
                  and opts.get("budget_skip") == "пропущено: дневной лимит",
                  opts)
            check(f"{prefix}: no page overflow with long title",
                  pr["pageOverflow"] <= 1, pr["pageOverflow"])
            check(f"{prefix}: panel no overflow",
                  not pr["panel"] or pr["panel"]["scrollW"]
                  <= pr["panel"]["clientW"] + 4, pr.get("panel"))
            for row in pr["rows"]:
                check(f"{prefix}: row {row['key']} contained/no overlap",
                      row["statusInsideRow"] and not row["childrenOverlap"], row)
                sr = row["statusRect"]
                if sr:
                    check(f"{prefix}: row {row['key']} in viewport/no clip",
                          sr["left"] >= -1 and sr["right"] <= w + 1
                          and sr["scrollW"] <= sr["clientW"] + 2
                          and sr["scrollH"] <= sr["clientH"] + 2, sr)
            record(f"{prefix} history", pr)
            tab.scroll_selector("[data-module-history]")
            tab.shot(f"{w}-all-statuses-history.png")
            if w == 320:
                tab.scroll_selector("[data-module-history-filter]")
                tab.shot(f"{w}-all-statuses-history-filter.png")

            tab.navigate(sc["base"], "#/modules/sleep")
            tab.wait_overview()
            pr = tab.eval(OVERVIEW_PROBE)
            prefix = f"{w}x{h} module all_statuses"
            check(f"{prefix}: no console/page errors", not tab.errors(),
                  tab.errors()[:5])
            check(f"{prefix}: now-line gate label",
                  "сон выключен для этого чата" in pr["nowText"], pr["nowText"])
            check(f"{prefix}: now-line no raw gate_disabled",
                  "gate_disabled" not in pr["nowText"], pr["nowText"])
            check(f"{prefix}: no page overflow long title",
                  pr["pageOverflow"] <= 1, pr["pageOverflow"])
            if pr.get("scope"):
                check(f"{prefix}: long title scope in viewport x",
                      pr["scope"]["left"] >= -1 and pr["scope"]["right"] <= w + 1,
                      pr["scope"])
            record(f"{prefix} overview", pr)
            if w in (1280, 320):
                tab.scroll_selector("[data-dream-panel]")
                tab.shot(f"{w}-all-statuses-module-overview.png")
            print(f"BU_VIEWPORT_DONE {vp_tag} checks={len(CHECKS)}", flush=True)
    finally:
        tab.close()

    failed = [c for c in CHECKS if not c["ok"]]
    summary = {
        "tool": "MCP Browser Use browser_exec (own Chromium, dedicated CDP tab)",
        "candidate": META.get("candidate"),
        "finished_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "total": len(CHECKS),
        "passed": len(CHECKS) - len(failed),
        "failed": len(failed),
        "failures": failed,
        "checks": CHECKS,
        "screenshots": SHOTS,
    }
    (JSON_DIR / "browseruse_checks.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (JSON_DIR / "browseruse_captures.json").write_text(
        json.dumps(CAPTURES, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Independent MCP Browser Use checks (own Chromium, not Playwright)",
        "# executed via MCP browser_exec on dedicated CDP tab; local isolated stand",
        f"# candidate: {META.get('candidate')}",
        f"BROWSER_USE_DONE total={summary['total']} passed={summary['passed']} failed={summary['failed']}",
    ]
    for f in failed[:50]:
        lines.append(f"FAIL {f['check']}: {str(f['detail'])[:300]}")
    (CHECKS_DIR / "browseruse.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines), flush=True)


run_all()
