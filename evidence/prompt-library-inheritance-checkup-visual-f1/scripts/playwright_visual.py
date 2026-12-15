#!/usr/bin/env python3
"""Independent Playwright Chromium rendered verification on isolated real-app stand.

Non-author evidence executor for PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL-F1.
Runs against the real local FastAPI app (scripts/stand.py) — real UI, real
HTTP contracts, real product services; only the external PG/Telegram boundaries
are isolated.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import (Api, KEY, LOCAL_A, LOCAL_A_2, LOCAL_B,  # noqa: E402
                    factory_checkup_prompt, sha256_text)
from stand import CHAT_A, CHAT_B, CHAT_C, OWNER_ID, make_init_data  # noqa: E402

GLOBAL_TEXT = factory_checkup_prompt()
GLOBAL_SHA = sha256_text(GLOBAL_TEXT)
NEW_OWN_C = (
    "НОВАЯ СОБСТВЕННАЯ ВЕРСИЯ ЧАТА C\n"
    "Создана из редактора после наследования.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
NEW_OWN_C_2 = (
    "ПОВТОРНАЯ СОБСТВЕННАЯ ВЕРСИЯ ЧАТА C\n"
    "Создана из редактора после восстановления и повторного наследования.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
SECOND_KEY = "prompts.summary_narrator_system_prompt"
SECOND_LOCAL = (
    "ЛОКАЛЬНАЯ ВЕРСИЯ РАССКАЗЧИКА САММАРИ\n"
    "Проверка второго поддерживаемого чатового промпта.\n\n"
    "ОБЪЁМ: до {max_symbols} символов."
)


class Checks:
    def __init__(self):
        self.items = []
        self.findings = []

    def add(self, name, ok, details=""):
        self.items.append({"name": name, "ok": bool(ok),
                           "details": str(details)})
        return bool(ok)

    def finding(self, severity, area, text, evidence=""):
        self.findings.append({"severity": severity, "area": area,
                              "text": text, "evidence": evidence})


def inject_init(ctx, init):
    ctx.add_init_script(
        "try { sessionStorage.setItem('initParams', JSON.stringify("
        "{tgWebAppData: " + json.dumps(init) + "})); "
        "sessionStorage.setItem('adminbot.initData', " + json.dumps(init) + "); "
        "} catch(e) {}"
    )


def boot_and_navigate(page, base, chat_id, key=KEY):
    page.goto(base + "/web/#/", wait_until="load")
    page.wait_for_function(
        "() => window.__adminbotVm && window.__adminbotVm.me "
        "&& window.__adminbotVm.modules && window.__adminbotVm.modules.length > 0",
        timeout=25000)
    page.wait_for_timeout(400)
    route = page.evaluate(
        """(key) => {
            const vm = window.__adminbotVm;
            let found = null;
            for (const m of (vm.modules || [])) {
              const items = vm.workspacePromptItems(m) || [];
              const it = items.find((x) => x.key === key)
                || items.find((x) => x.stage === key);
              if (it) { found = {m, it}; break; }
            }
            if (!found) return {err: 'prompt key not found in modules', key};
            const slug = vm.routeSlugOf(found.m);
            const route = '#/ai/prompts/' + slug
              + (found.it.stage ? '/' + found.it.stage : '')
              + '/' + encodeURIComponent(found.it.key);
            vm.navigateTo(route);
            return {route, slug, key: found.it.key};
        }""", key)
    if route.get("err"):
        raise RuntimeError(str(route))
    page.wait_for_selector("[data-prompt-editor] [data-pv-key]", timeout=20000)
    page.wait_for_function(
        """(key) => {
            const card = document.querySelector('[data-prompt-editor] [data-pv-key]');
            const st = document.querySelector('[data-prompt-editor] [data-pv-state]');
            return card && card.getAttribute('data-pv-key') === key && st
              && !((st.textContent || '').includes('Проверяем состояние'));
        }""", arg=key, timeout=20000)
    page.wait_for_timeout(350)
    return route


def wait_state(page, text, timeout=20000):
    page.wait_for_function(
        """(want) => {
            const el = document.querySelector('[data-prompt-editor] [data-pv-state]');
            return !!(el && (el.textContent || '').includes(want));
        }""", arg=text, timeout=timeout)
    page.wait_for_timeout(300)


def snapshot(page):
    return page.evaluate(
        """() => {
            const ed = document.querySelector('[data-prompt-editor]');
            if (!ed) return {err: 'no editor'};
            const card = ed.querySelector('.pv');
            const ta = ed.querySelector('textarea');
            const btn = ed.querySelector('[data-pv-inherit-global]');
            const save = ed.querySelector('[data-pv-save]');
            const discard = ed.querySelector('[data-pv-discard]');
            const hist = ed.querySelector('[data-prompt-history-toggle]');
            const state = ed.querySelector('[data-pv-state]');
            const scope = card ? card.querySelector('[data-pv-scope]') : null;
            const title = card ? card.querySelector('.pv-title') : null;
            const notice = ed.querySelector('[data-pv-notice]');
            const dirty = card ? card.querySelector('[data-pv-dirty]') : null;
            const meta = document.querySelector('[data-prompt-meta]');
            const metaSource = document.querySelector('[data-meta-source]');
            const inline = ed.querySelector('[data-pv-inline-result]')
              || document.querySelector('[data-pv-inline-result]');
            const inlineDismiss = inline ? inline.querySelector(
              '[data-pv-inline-result-dismiss]') : null;
            const historyCount = card ? card.querySelector(
              '[data-pv-history-count]') : null;
            const eff = ed.querySelector('[data-pv-effective] pre');
            const rect = (el) => {
              if (!el) return null;
              const r = el.getBoundingClientRect();
              return {x:+r.x.toFixed(1), y:+r.y.toFixed(1),
                      w:+r.width.toFixed(1), h:+r.height.toFixed(1),
                      top:+r.top.toFixed(1), bottom:+r.bottom.toFixed(1),
                      left:+r.left.toFixed(1), right:+r.right.toFixed(1)};
            };
            return {
              state: state ? state.textContent.trim() : null,
              scope: scope ? scope.textContent.trim() : null,
              title: title ? title.textContent.trim() : null,
              text: ta ? ta.value : null,
              textLen: ta ? ta.value.length : 0,
              inherit: btn ? {text: btn.textContent.trim(),
                              disabled: !!btn.disabled,
                              title: btn.getAttribute('title') || '',
                              rect: rect(btn)} : null,
              save: save ? {text: save.textContent.trim(),
                            disabled: !!save.disabled,
                            rect: rect(save)} : null,
              discard: discard ? {text: discard.textContent.trim(),
                                  disabled: !!discard.disabled,
                                  rect: rect(discard)} : null,
              history: hist ? {text: hist.textContent.replace(/\\s+/g,' ').trim(),
                               ariaExpanded: hist.getAttribute('aria-expanded'),
                               rect: rect(hist)} : null,
              notice: notice ? notice.textContent.trim() : null,
              sourceText: meta ? meta.innerText.replace(/\\s+/g, ' ').trim() : '',
              metaSource: metaSource ? metaSource.textContent.trim() : '',
              historyCount: historyCount ? historyCount.textContent.trim() : null,
              inline: inline ? {
                text: (inline.innerText || '').replace(/\\s+/g, ' ').trim(),
                role: inline.getAttribute('role') || '',
                live: inline.getAttribute('aria-live') || '',
                visible: (() => {
                  const r = inline.getBoundingClientRect();
                  const cs = getComputedStyle(inline);
                  return !!(r.width > 0 && r.height > 0
                    && cs.display !== 'none' && cs.visibility !== 'hidden'
                    && r.top >= -1 && r.bottom <= window.innerHeight + 1);
                })(),
                insideX: (() => {
                  const r = inline.getBoundingClientRect();
                  return r.left >= -1 && r.right <= window.innerWidth + 1;
                })(),
                clipped: inline.scrollWidth > inline.clientWidth + 1
                  || inline.scrollHeight > inline.clientHeight + 1,
                rect: rect(inline),
                dismiss: inlineDismiss ? {
                  ariaLabel: inlineDismiss.getAttribute('aria-label') || '',
                  title: inlineDismiss.getAttribute('title') || '',
                  rect: rect(inlineDismiss),
                } : null,
              } : null,
              panelOpen: !!document.querySelector('[data-pv-panel]'),
              effectiveDetail: eff ? (eff.textContent || '') : '',
              dirty: !!dirty,
              dirtyText: dirty ? dirty.textContent.trim() : '',
              taAria: ta ? (ta.getAttribute('aria-label') || '') : '',
              cardScopeAria: card ? (card.getAttribute('aria-label') || '') : '',
              hscroll: document.documentElement.scrollWidth - window.innerWidth,
              vw: window.innerWidth,
              vh: window.innerHeight,
              activeChat: window.__adminbotVm ? window.__adminbotVm.activeChatId : null,
              promptKey: card ? card.getAttribute('data-pv-key') : null,
            };
        }""")


def check_layout(page, checks, prefix, mobile=False):
    m = snapshot(page)
    checks.add(prefix + ": no horizontal overflow",
               m["hscroll"] <= 1, "hscroll=%s vw=%s" % (m["hscroll"], m["vw"]))
    # scroll editor card into view for control visibility/occlusion checks
    page.evaluate(
        "() => { const ed=document.querySelector('[data-prompt-editor]'); "
        "if (ed) ed.scrollIntoView({block:'start'}); }")
    page.wait_for_timeout(150)
    controls = page.evaluate(
        """() => {
            const ed = document.querySelector('[data-prompt-editor]');
            const out = {};
            const sels = {
              inherit: '[data-pv-inherit-global]',
              save: '[data-pv-save]',
              discard: '[data-pv-discard]',
              history: '[data-prompt-history-toggle]',
            };
            for (const [name, sel] of Object.entries(sels)) {
              const el = ed.querySelector(sel);
              if (!el) { out[name] = null; continue; }
              el.scrollIntoView({block: 'center', inline: 'nearest'});
              const r = el.getBoundingClientRect();
              const cs = getComputedStyle(el);
              const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
              const hit = document.elementFromPoint(cx, cy);
              const vis = !!(r.width > 0 && r.height > 0
                && cs.visibility !== 'hidden' && cs.display !== 'none');
              out[name] = {
                visible: vis,
                rect: {left:+r.left.toFixed(1), right:+r.right.toFixed(1),
                       top:+r.top.toFixed(1), bottom:+r.bottom.toFixed(1),
                       w:+r.width.toFixed(1), h:+r.height.toFixed(1)},
                insideX: r.left >= -1 && r.right <= window.innerWidth + 1,
                insideY: r.top >= -1 && r.bottom <= window.innerHeight + 1,
                clipped: el.scrollWidth > el.clientWidth + 1
                         || el.scrollHeight > el.clientHeight + 1,
                occluded: !(hit && (hit === el || el.contains(hit))),
                ariaLabel: el.getAttribute('aria-label') || '',
                text: (el.textContent || '').replace(/\\s+/g, ' ').trim(),
                fontWeight: cs.fontWeight,
                fontSize: cs.fontSize,
                color: cs.color,
                bg: cs.backgroundColor,
              };
            }
            const card = ed.querySelector('.pv');
            const cardR = card ? card.getBoundingClientRect() : null;
            const ta = ed.querySelector('textarea');
            const taR = ta ? ta.getBoundingClientRect() : null;
            return {controls: out,
                    card: cardR ? {left:+cardR.left.toFixed(1),
                                   right:+cardR.right.toFixed(1),
                                   w:+cardR.width.toFixed(1)} : null,
                    ta: taR ? {left:+taR.left.toFixed(1),
                               right:+taR.right.toFixed(1),
                               w:+taR.width.toFixed(1),
                               h:+taR.height.toFixed(1)} : null};
        }""")
    for name, c in controls["controls"].items():
        if c is None:
            continue
        checks.add("%s: %s visible" % (prefix, name), c["visible"], c)
        checks.add("%s: %s inside viewport horizontally" % (prefix, name),
                   c["insideX"], c["rect"])
        checks.add("%s: %s reachable vertically" % (prefix, name),
                   c.get("insideY", True), c["rect"])
        checks.add("%s: %s not clipped" % (prefix, name),
                   not c["clipped"], c)
        checks.add("%s: %s not obscured" % (prefix, name),
                   not c["occluded"], c)
        if mobile and name in ("inherit", "save", "history"):
            # existing owner rule: mobile touch targets >=44px CSS (allow 1px rounding/0.5)
            checks.add("%s: %s touch target >=43px" % (prefix, name),
                       c["rect"]["h"] >= 43, c["rect"])
    if controls["card"]:
        checks.add(prefix + ": card inside viewport horizontally",
                   controls["card"]["left"] >= -1
                   and controls["card"]["right"] <= m["vw"] + 1,
                   controls["card"])
    if controls["ta"]:
        checks.add(prefix + ": textarea inside viewport horizontally",
                   controls["ta"]["left"] >= -1
                   and controls["ta"]["right"] <= m["vw"] + 1,
                   controls["ta"])
    # focus + accessibility: move keyboard focus to an enabled editor control
    # so :focus-visible applies (programmatic mouse-modality focus does not).
    page.evaluate(
        "() => { const ta = document.querySelector("
        "'[data-prompt-editor] textarea'); if (ta) ta.focus(); }")
    page.wait_for_timeout(80)
    focus = None
    for key in ("Shift+Tab", "Tab"):
        page.keyboard.press(key)
        page.wait_for_timeout(100)
        cand = page.evaluate(
            """() => {
                const ed = document.querySelector('[data-prompt-editor]');
                const a = document.activeElement;
                if (!ed || !a || !ed.contains(a)) return null;
                const cs = getComputedStyle(a);
                return {
                  tag: a.tagName,
                  text: (a.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 80),
                  outlineStyle: cs.outlineStyle,
                  outlineWidth: cs.outlineWidth,
                  outlineColor: cs.outlineColor,
                  boxShadow: cs.boxShadow,
                  focusVisible: a.matches(':focus-visible'),
                };
            }""")
        if cand:
            focus = cand
            break
    checks.add(prefix + ": control receives keyboard focus",
               bool(focus), focus)
    has_ring = bool(focus) and (
        (focus.get("outlineStyle") not in (None, "", "none")
         and focus.get("outlineWidth") not in (None, "", "0px"))
        or focus.get("boxShadow") not in (None, "", "none"))
    checks.add(prefix + ": focused control has visible focus style",
               bool(has_ring), focus)
    return m, controls


def install_handlers(page, state):
    def on_dialog(d):
        msg = d.message or ""
        state["dialogs"].append(msg)
        accept = True
        for rule in state["dialog_policy"]:
            if rule["contains"] in msg:
                accept = rule["accept"]
                break
        if accept:
            d.accept()
        else:
            d.dismiss()

    page.on("dialog", on_dialog)
    page.on("console", lambda m: state["console_errors"].append(
        {"type": m.type, "text": m.text[:400]})
        if m.type == "error" else None)
    page.on("pageerror", lambda e: state["page_errors"].append(str(e)[:600]))
    page.on("request", lambda r: state["requests"].append({
        "method": r.method, "url": r.url.replace(state["base"], ""),
        "post": (r.post_data or "")[:500],
        "chat": r.headers.get("x-chat-id"),
    }) if "/api/" in r.url else None)
    page.on("response", lambda r: state["responses"].append({
        "status": r.status, "method": r.request.method,
        "url": r.url.replace(state["base"], ""),
    }) if "/api/prompts/" in r.url or "/api/config" in r.url else None)


def open_context(browser, base, init, chat_id, width, height):
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        is_mobile=width <= 430, has_touch=width <= 430)
    inject_init(ctx, init)
    ctx.add_init_script(
        "try { localStorage.setItem('adminbot.active_chat_id', '%d'); }"
        " catch(e) {}" % chat_id)
    page = ctx.new_page()
    page.set_default_timeout(25000)
    state = {
        "base": base, "dialogs": [], "console_errors": [],
        "page_errors": [], "requests": [], "responses": [],
        "dialog_policy": [{"contains": "Наследовать глобальную версию?",
                           "accept": True},
                          {"contains": "Применить эту версию",
                           "accept": True},
                          {"contains": "Действующий текст промпта изменён",
                           "accept": True},
                          {"contains": "Есть несохранённые изменения",
                           "accept": True}],
    }
    install_handlers(page, state)
    return ctx, page, state


def core_view(browser, api, shots, width, height, label):
    c = Checks()
    api.reset()
    api.save_chat(CHAT_A, KEY, LOCAL_A)
    api.save_chat(CHAT_B, KEY, LOCAL_B)
    v0 = api.chat_versions(CHAT_A)
    local_rev = v0["effective_revision_id"]
    global_versions = api.versions(KEY, None)
    global_rev_before = global_versions.get("effective_revision_id")
    global_hash_before = global_versions.get("effective_content_hash")
    global_value_before = api.prompt_item(CHAT_A)["global_value"]

    ctx, page, st = open_context(browser, api.base, make_init_data(OWNER_ID),
                                 CHAT_A, width, height)
    try:
        boot_and_navigate(page, api.base, CHAT_A, KEY)
        wait_state(page, "Действует собственная версия чата")
        m = snapshot(page)
        c.add("%s: local override status copy" % label,
              m["state"] == "Действует собственная версия чата", m["state"])
        c.add("%s: inherit button copy" % label,
              m["inherit"] and "Наследовать глобальную версию" in m["inherit"]["text"],
              m["inherit"])
        c.add("%s: inherit button enabled" % label,
              m["inherit"] and not m["inherit"]["disabled"], m["inherit"])
        c.add("%s: local override text exact" % label,
              m["text"] == LOCAL_A, "len=%s sha=%s" % (
                  m["textLen"], sha256_text(m["text"] or "")[:12]))
        c.add("%s: scope label names selected chat" % label,
              "Этот чат" in (m["scope"] or "") and "чат A" in (m["scope"] or ""),
              m["scope"])
        c.add("%s: editor title human" % label,
              m["title"] == "Системный промпт чекапа", m["title"])
        c.add("%s: textarea accessible label" % label,
              m["taAria"] == "Текст промпта", m["taAria"])
        c.add("%s: local source label says chat override" % label,
              "Локальное переопределение" in m["sourceText"],
              m["sourceText"][:200])
        c.add("%s: local editor scope source says chat settings" % label,
              "Локальное переопределение для этой области" in m["sourceText"]
              and "настройки чата" in m["sourceText"]
              and "наследуется из глобальной" not in m["sourceText"],
              {"metaSource": m["metaSource"], "sourceText": m["sourceText"][:240]})
        m2, controls = check_layout(page, c, label + " local", mobile=width <= 430)
        page.screenshot(path=str(shots / ("pw_%s_local.png" % label)),
                        full_page=True)

        # 1) unsaved draft warning + cancel keeps state/draft
        page.evaluate(
            """() => { const ta = document.querySelector(
                 '[data-prompt-editor] textarea');
               ta.value = ta.value + '\\nНЕСОХРАНЁННЫЙ ЧЕРНОВИК';
               ta.dispatchEvent(new Event('input', {bubbles: true})); }""")
        page.wait_for_timeout(250)
        md = snapshot(page)
        c.add("%s: unsaved draft indicator shown" % label, md["dirty"],
              md["dirtyText"])
        st["dialogs"].clear()
        st["dialog_policy"] = [{"contains": "Наследовать глобальную версию?",
                                "accept": False}]
        page.click("[data-pv-inherit-global]")
        page.wait_for_timeout(650)
        cancel_dialog = " ".join(st["dialogs"])
        c.add("%s: dirty draft warning in inherit confirm" % label,
              "Несохранённые изменения в поле будут заменены" in cancel_dialog,
              cancel_dialog)
        mc = snapshot(page)
        c.add("%s: cancel inherit keeps local state" % label,
              mc["state"] == "Действует собственная версия чата"
              and mc["inherit"] is not None, mc["state"])
        c.add("%s: cancel inherit keeps draft" % label,
              "НЕСОХРАНЁННЫЙ ЧЕРНОВИК" in (mc["text"] or ""), mc["dirty"])
        view_cancel = api.chat_versions(CHAT_A)
        c.add("%s: cancel inherit keeps server override/revision" % label,
              view_cancel["effective_origin"] == "chat_override"
              and api.prompt_item(CHAT_A)["chat_source"] == "chat",
              view_cancel.get("effective_origin"))

        # 2) accept inherit: identity/history/canonical request
        st["dialogs"].clear()
        st["requests"].clear()
        st["responses"].clear()
        st["dialog_policy"] = [{"contains": "Наследовать глобальную версию?",
                                "accept": True}]
        page.click("[data-pv-inherit-global]")
        wait_state(page, "Наследуется глобальная версия")
        page.wait_for_timeout(600)
        mi = snapshot(page)
        c.add("%s: inherited status copy" % label,
              mi["state"] == "Наследуется глобальная версия", mi["state"])
        c.add("%s: inherit button hidden after inherit" % label,
              mi["inherit"] is None, mi["inherit"])
        c.add("%s: global prompt bytes shown unchanged" % label,
              mi["text"] == GLOBAL_TEXT and len(mi["text"]) == len(GLOBAL_TEXT)
              and sha256_text(mi["text"]) == GLOBAL_SHA,
              "len=%s sha=%s" % (mi["textLen"], sha256_text(mi["text"] or "")[:16]))
        c.add("%s: draft replaced by inherited global prompt" % label,
              "НЕСОХРАНЁННЫЙ ЧЕРНОВИК" not in (mi["text"] or ""),
              mi["textLen"])
        c.add("%s: inherited source label says global inheritance" % label,
              "Значение наследуется из глобальной конфигурации" in mi["sourceText"]
              and "Локальное переопределение" not in mi["sourceText"],
              mi["sourceText"][:240])
        c.add("%s: inherited dirty indicator cleared" % label,
              not mi["dirty"], mi["dirty"])
        dels = [r for r in st["requests"]
                if r["method"] == "DELETE"
                and r["url"].startswith("/api/config/chat/" + KEY)]
        c.add("%s: one canonical DELETE inherit request" % label,
              len(dels) == 1, dels)
        c.add("%s: DELETE scoped to selected chat header" % label,
              bool(dels) and dels[0].get("chat") == str(CHAT_A), dels)
        c.add("%s: DELETE carries optimistic token" % label,
              bool(dels) and "expected_updated_at=" in dels[0]["url"], dels)
        c.add("%s: no console/page errors in normal path" % label,
              not st["console_errors"] and not st["page_errors"],
              {"console": st["console_errors"], "page": st["page_errors"]})
        page.screenshot(path=str(shots / ("pw_%s_inherited.png" % label)),
                        full_page=True)
        check_layout(page, c, label + " inherited", mobile=width <= 430)

        # independent API oracle after inherit
        v1 = api.chat_versions(CHAT_A)
        item1 = api.prompt_item(CHAT_A)
        global_now = api.versions(KEY, None)
        state1 = api.state()
        overrides1 = state1["chat_profiles"][str(CHAT_A)]["overrides_keys"]
        c.add("%s: API oracle: override removed" % label,
              KEY not in overrides1 and item1["chat_source"] != "chat",
              {"overrides": overrides1, "chat_source": item1.get("chat_source")})
        c.add("%s: API oracle: effective origin global" % label,
              v1["effective_origin"] == "global"
              and v1["effective_status"] == "matched"
              and v1["effective_content_hash"] == global_hash_before,
              {k: v1.get(k) for k in ("effective_origin", "effective_status",
                                      "effective_content_hash")})
        revs1 = {r["revision_id"]: r for r in (v1.get("revisions") or [])}
        c.add("%s: API oracle: local revision retained in history" % label,
              local_rev in revs1, list(revs1))
        evs1 = v1.get("activations") or []
        inherit_ev = next((e for e in evs1
                           if e.get("kind") == "chat_inherit_reset"), None)
        c.add("%s: API oracle: inherit event label/reason" % label,
              bool(inherit_ev)
              and inherit_ev.get("source_label") == "переход к наследованию"
              and "собственная версия чата сохранена" in (inherit_ev.get("reason_text") or "")
              and inherit_ev.get("revision_id") == local_rev,
              inherit_ev)
        c.add("%s: API oracle: global unchanged by inherit" % label,
              api.prompt_item(CHAT_A)["global_value"] == global_value_before
              and global_now.get("effective_revision_id") == global_rev_before
              and global_now.get("effective_content_hash") == global_hash_before,
              {"before": global_rev_before, "after": global_now.get("effective_revision_id")})

        # 3) UI history shows own/local -> returned to inheritance -> restored events
        page.click("[data-prompt-history-toggle]")
        page.wait_for_selector("[data-pv-panel]", timeout=15000)
        page.wait_for_timeout(600)
        hist_before = page.evaluate(
            """() => {
                const p = document.querySelector('[data-pv-panel]');
                const row = p.querySelector('[data-prompt-history-revision]');
                const toggle = p.querySelector('[data-pv-events-toggle]');
                return {active: (p.querySelector('[data-pv-panel-active]') || {}).textContent,
                        panelLabel: p.getAttribute('aria-label') || '',
                        rows: [...p.querySelectorAll('[data-prompt-history-revision]')]
                          .map((x) => x.getAttribute('data-prompt-history-revision')),
                        eventsToggle: toggle ? toggle.textContent.trim() : null,
                        closeAria: (p.querySelector('[data-pv-panel-close]') || {})
                          .getAttribute ? (p.querySelector('[data-pv-panel-close]')
                            .getAttribute('aria-label') || '') : ''};
            }""")
        c.add("%s: history panel opens with local revision" % label,
              local_rev in hist_before["rows"], hist_before)
        c.add("%s: history active label names global version" % label,
              "глобальная версия" in (hist_before["active"] or ""),
              hist_before["active"])
        c.add("%s: history panel accessible label" % label,
              "История версий промпта" in hist_before["panelLabel"]
              and hist_before["closeAria"] == "Закрыть историю версий",
              hist_before)
        # Dismiss the sticky server confirmation first so it cannot cover
        # the secondary events toggle in narrow/short viewports (it has an
        # explicit accessible dismiss control).
        dismiss_res = page.locator("[data-pv-result-dismiss]")
        if dismiss_res.count():
            dismiss_res.first.click()
            page.wait_for_timeout(200)
        page.locator("[data-pv-events-toggle]").scroll_into_view_if_needed()
        page.click("[data-pv-events-toggle]")
        page.wait_for_selector("[data-pv-events]", timeout=10000)
        page.wait_for_timeout(350)
        events_text = page.evaluate(
            "() => document.querySelector('[data-pv-events]').innerText.replace(/\\s+/g, ' ')")
        c.add("%s: inherit event visible in history actions" % label,
              "переход к наследованию" in events_text, events_text[:500])
        c.add("%s: own local version event visible in history actions" % label,
              "ручная" in events_text and "была применена" in events_text,
              events_text[:500])
        page.screenshot(path=str(shots / ("pw_%s_history.png" % label)),
                        full_page=True)

        # click local row -> exact text -> restore
        page.click('[data-prompt-history-revision="%s"]' % local_rev)
        page.wait_for_selector("[data-pv-detail]", timeout=15000)
        page.wait_for_function(
            "() => !!document.querySelector('[data-pv-view-body]')",
            timeout=15000)
        page.wait_for_timeout(300)
        detail = page.evaluate(
            """() => {
                const body = document.querySelector('[data-pv-view-body]');
                const act = document.querySelector('[data-pv-row-activate]');
                return {body: body ? body.textContent : null,
                        activate: !!act,
                        activateDisabled: act ? !!act.disabled : null,
                        detailAria: (document.querySelector('[data-pv-panel]') || {})
                          .getAttribute ? document.querySelector('[data-pv-panel]')
                          .getAttribute('aria-label') : ''};
            }""")
        c.add("%s: history detail shows exact local text" % label,
              detail["body"] == LOCAL_A, "len=%s" % len(detail["body"] or ""))
        c.add("%s: restore activation available for local revision" % label,
              detail["activate"] and not detail["activateDisabled"], detail)
        st["dialogs"].clear()
        st["requests"].clear()
        st["dialog_policy"] = [{"contains": "Применить эту версию",
                                "accept": True}]
        page.click("[data-pv-row-activate]")
        wait_state(page, "Действует собственная версия чата")
        page.wait_for_timeout(700)
        restore_dialog = " ".join(st["dialogs"])
        acts = [r for r in st["requests"]
                if r["method"] == "POST" and "/activate" in r["url"]]
        c.add("%s: restore confirm explains local activation" % label,
              "Применить эту версию" in restore_dialog, restore_dialog)
        c.add("%s: restore activation sent once to local revision" % label,
              len(acts) == 1 and local_rev in (acts[0].get("post") or ""),
              acts)
        mr = snapshot(page)
        c.add("%s: restored status shows local override" % label,
              mr["state"] == "Действует собственная версия чата", mr["state"])
        c.add("%s: restored local text exact" % label,
              mr["text"] == LOCAL_A, "len=%s" % mr["textLen"])
        c.add("%s: inherit button visible again after restore" % label,
              mr["inherit"] is not None, mr["inherit"])
        v2 = api.chat_versions(CHAT_A)
        evs2 = v2.get("activations") or []
        rollback = next((e for e in evs2
                         if e.get("kind") == "manual_rollback"
                         and e.get("revision_id") == local_rev), None)
        c.add("%s: API oracle: restore activates chat override only" % label,
              v2["effective_origin"] == "chat_override"
              and v2["effective_content_hash"] == sha256_text(LOCAL_A)[:12]
              and api.prompt_item(CHAT_A)["global_value"] == global_value_before
              and api.versions(KEY, None).get("effective_revision_id") == global_rev_before,
              {"origin": v2.get("effective_origin"),
               "global": api.versions(KEY, None).get("effective_revision_id")})
        c.add("%s: API oracle: restore event label" % label,
              bool(rollback)
              and rollback.get("source_label") == "восстановлена сохранённая версия",
              rollback)
        open_panel = page.locator("[data-pv-panel]").count() > 0
        if open_panel:
            page.screenshot(path=str(shots / ("pw_%s_restored_panel.png" % label)),
                            full_page=True)
            page.click("[data-pv-panel-close]")
            page.wait_for_timeout(250)
        page.screenshot(path=str(shots / ("pw_%s_restored.png" % label)),
                        full_page=True)
        check_layout(page, c, label + " restored", mobile=width <= 430)

        # 4) reopen editor after reload: state/history persist
        page.reload(wait_until="load")
        page.wait_for_function(
            "() => window.__adminbotVm && window.__adminbotVm.me "
            "&& window.__adminbotVm.modules && window.__adminbotVm.modules.length > 0",
            timeout=25000)
        boot_and_navigate(page, api.base, CHAT_A, KEY)
        wait_state(page, "Действует собственная версия чата")
        mre = snapshot(page)
        c.add("%s: state persists after editor reopen/reload" % label,
              mre["state"] == "Действует собственная версия чата"
              and mre["text"] == LOCAL_A
              and mre["inherit"] is not None,
              {"state": mre["state"], "len": mre["textLen"]})
        page.click("[data-prompt-history-toggle]")
        page.wait_for_selector("[data-pv-panel]", timeout=15000)
        page.wait_for_timeout(500)
        dismiss_res2 = page.locator("[data-pv-result-dismiss]")
        if dismiss_res2.count():
            dismiss_res2.first.click()
            page.wait_for_timeout(200)
        page.click("[data-pv-events-toggle]")
        page.wait_for_selector("[data-pv-events]", timeout=10000)
        page.wait_for_timeout(300)
        ev_re = page.evaluate(
            "() => document.querySelector('[data-pv-events]').innerText.replace(/\\s+/g, ' ')")
        c.add("%s: history events persist after reopen" % label,
              "переход к наследованию" in ev_re
              and "восстановлена сохранённая версия" in ev_re,
              ev_re[:600])
        page.click("[data-pv-panel-close]")
        page.wait_for_timeout(250)

        # 5) chat switching + independence (UI scope selector)
        def pick_scope(text):
            page.click(".scope-trigger")
            page.wait_for_selector("#scope-panel", timeout=10000)
            page.wait_for_timeout(250)
            page.locator(".scope-option", has_text=text).first.click()
            page.wait_for_timeout(900)

        pick_scope("чат B")
        wait_state(page, "Действует собственная версия чата")
        mb = snapshot(page)
        c.add("%s: UI chat switch to B shows B own version" % label,
              mb["state"] == "Действует собственная версия чата"
              and mb["text"] == LOCAL_B
              and "чат B" in (mb["scope"] or "")
              and mb["inherit"] is not None,
              {"state": mb["state"], "scope": mb["scope"],
               "len": mb["textLen"]})
        c.add("%s: chat A restore did not mutate chat B on server" % label,
              api.chat_versions(CHAT_B)["effective_origin"] == "chat_override"
              and api.prompt_item(CHAT_B)["value"] == LOCAL_B,
              api.chat_versions(CHAT_B)["effective_origin"])
        pick_scope("чат A")
        wait_state(page, "Действует собственная версия чата")
        ma = snapshot(page)
        c.add("%s: return to chat A keeps A own version" % label,
              ma["text"] == LOCAL_A and "чат A" in (ma["scope"] or ""),
              {"scope": ma["scope"], "len": ma["textLen"]})

        # 6) global scope via UI: no inherit/reset button, global prompt exact
        pick_scope("Весь бот")
        wait_state(page, "Действует глобальная версия")
        mg = snapshot(page)
        c.add("%s: global scope status copy" % label,
              mg["state"] == "Действует глобальная версия", mg["state"])
        c.add("%s: global scope label" % label,
              mg["scope"] == "Глобально", mg["scope"])
        c.add("%s: global scope shows global prompt bytes unchanged" % label,
              mg["text"] == GLOBAL_TEXT and sha256_text(mg["text"]) == GLOBAL_SHA,
              "len=%s sha=%s" % (mg["textLen"], sha256_text(mg["text"] or "")[:16]))
        c.add("%s: global scope checkup prompt len/sha exact" % label,
              mg["textLen"] == len(GLOBAL_TEXT) == 3462
              and sha256_text(mg["text"] or "") == GLOBAL_SHA,
              {"len": mg["textLen"], "sha": sha256_text(mg["text"] or "")})
        inherit_count = page.locator("[data-pv-inherit-global]").count()
        c.add("%s: global scope has no inherit/reset button" % label,
              inherit_count == 0 and mg["inherit"] is None,
              {"count": inherit_count})
        body_global = page.locator("body").inner_text()
        c.add("%s: no 'Наследовать глобальную версию' control in global scope" % label,
              "Наследовать глобальную версию" not in body_global,
              "button text absent from page")
        page.screenshot(path=str(shots / ("pw_%s_global.png" % label)),
                        full_page=True)
        check_layout(page, c, label + " global", mobile=width <= 430)

        # switch back to A for later screenshots/state
        pick_scope("чат A")
        wait_state(page, "Действует собственная версия чата")
        return c, {"local_rev": local_rev,
                   "global_rev_before": global_rev_before,
                   "global_sha": GLOBAL_SHA,
                   "global_len": len(GLOBAL_TEXT)}

    finally:
        ctx.close()


def pick_scope_ui(page, text):
    page.click(".scope-trigger")
    page.wait_for_selector("#scope-panel", timeout=10000)
    page.wait_for_timeout(250)
    page.locator(".scope-option", has_text=text).first.click()
    page.wait_for_timeout(900)


def history_snapshot(page):
    return page.evaluate(
        """() => {
            const p = document.querySelector('[data-pv-panel]');
            if (!p) return {open: false};
            const active = p.querySelector('[data-pv-panel-active]');
            const toggle = p.querySelector('[data-pv-events-toggle]');
            const body = p.querySelector('[data-pv-view-body]');
            return {
              open: true,
              active: active ? (active.textContent || '').trim() : '',
              panelLabel: p.getAttribute('aria-label') || '',
              rows: [...p.querySelectorAll('[data-prompt-history-revision]')]
                .map((x) => x.getAttribute('data-prompt-history-revision')),
              eventsToggle: toggle ? toggle.textContent.trim() : null,
              eventsOpen: !!p.querySelector('[data-pv-events]'),
              detailBody: body ? body.textContent : null,
            };
        }""")


def open_history(page):
    if page.locator("[data-pv-panel]").count() == 0:
        page.click("[data-prompt-history-toggle]")
        page.wait_for_selector("[data-pv-panel]", timeout=15000)
        page.wait_for_timeout(500)
    # Dismiss any sticky server result so it cannot cover secondary controls.
    dismiss = page.locator("[data-pv-result-dismiss]")
    if dismiss.count():
        dismiss.first.click()
        page.wait_for_timeout(200)


def show_history_events(page):
    if page.locator("[data-pv-events]").count() == 0:
        page.locator("[data-pv-events-toggle]").scroll_into_view_if_needed()
        page.click("[data-pv-events-toggle]")
        page.wait_for_selector("[data-pv-events]", timeout=10000)
        page.wait_for_timeout(350)
    return page.evaluate(
        "() => document.querySelector('[data-pv-events]').innerText.replace(/\\s+/g, ' ')")


def close_history(page):
    if page.locator("[data-pv-panel]").count() > 0:
        btn = page.locator("[data-pv-panel-close]")
        if btn.count():
            btn.first.click()
            page.wait_for_timeout(300)


def save_own_from_inherited(browser, api, shots, width, height, label):
    """F-1 closure: UI create own version from inherited chat C via existing
    editor; verify immediate status/source/text/dirty/history/inherit button,
    inherit global behavior, restoration, own version again and global scope."""
    c = Checks()
    api.reset()
    ctx, page, st = open_context(browser, api.base, make_init_data(OWNER_ID),
                                 CHAT_C, width, height)
    try:
        boot_and_navigate(page, api.base, CHAT_C, KEY)
        wait_state(page, "Наследуется глобальная версия")
        global_versions0 = api.versions(KEY, None)
        global_rev0 = global_versions0.get("effective_revision_id")
        global_hash0 = global_versions0.get("effective_content_hash")
        global_value0 = api.prompt_item(CHAT_C)["global_value"]
        m0 = snapshot(page)
        c.add("%s: chat C initially inherits global" % label,
              m0["state"] == "Наследуется глобальная версия"
              and m0["inherit"] is None and m0["text"] == GLOBAL_TEXT
              and "Значение наследуется из глобальной конфигурации" in m0["sourceText"],
              {"state": m0["state"], "len": m0["textLen"],
               "source": m0["sourceText"][:120]})
        page.evaluate(
            """(txt) => { const ta = document.querySelector(
                 '[data-prompt-editor] textarea'); ta.value = txt;
               ta.dispatchEvent(new Event('input', {bubbles: true})); }""",
            NEW_OWN_C)
        page.wait_for_timeout(250)
        md = snapshot(page)
        c.add("%s: editing inherited text marks draft dirty" % label,
              md["dirty"] and md["save"] and not md["save"]["disabled"],
              {"dirty": md["dirty"], "save": md["save"]})
        st["requests"].clear()
        st["responses"].clear()
        page.click("[data-pv-save]")
        wait_state(page, "Действует собственная версия чата", timeout=10000)
        page.wait_for_timeout(700)
        post = [r for r in st["requests"]
                if r["method"] == "POST" and r["url"] == "/api/config"]
        c.add("%s: save own version via editor sends POST config once" % label,
              len(post) == 1, post)
        c.add("%s: own-version save scoped to selected chat C" % label,
              bool(post) and post[0].get("chat") == str(CHAT_C), post)
        post_payload = {}
        if post:
            try:
                post_payload = json.loads(post[0].get("post") or "{}")
            except Exception:
                post_payload = {}
        post_values = {
            it.get("key"): it.get("value")
            for it in (post_payload.get("items") or [])
            if isinstance(it, dict)
        }
        c.add("%s: own-version save carries new prompt text" % label,
              bool(post) and post_values.get(KEY) == NEW_OWN_C,
              {"sent_len": len(post_values.get(KEY) or ""),
               "expected_len": len(NEW_OWN_C)} if post else "no POST")
        v = api.chat_versions(CHAT_C)
        c.add("%s: server created chat override from editor save" % label,
              v["effective_origin"] == "chat_override"
              and v["effective_status"] == "matched"
              and api.prompt_item(CHAT_C)["value"] == NEW_OWN_C,
              {"origin": v.get("effective_origin"),
               "status": v.get("effective_status"),
               "len": len(api.prompt_item(CHAT_C)["value"] or "")})
        own_rev = v.get("effective_revision_id")
        c.add("%s: server created new local revision" % label,
              bool(own_rev) and own_rev != global_rev0, own_rev)
        m1 = snapshot(page)
        # Immediate (no reload/reopen) card/editor state after own save.
        c.add("%s: immediate UI status after own-version save" % label,
              m1["state"] == "Действует собственная версия чата",
              m1["state"])
        c.add("%s: immediate inherit button visible/enabled after own save" % label,
              bool(m1["inherit"])
              and "Наследовать глобальную версию" in m1["inherit"]["text"]
              and not m1["inherit"]["disabled"],
              m1["inherit"])
        c.add("%s: immediate saved own text exact" % label,
              m1["text"] == NEW_OWN_C, "len=%s" % m1["textLen"])
        c.add("%s: immediate dirty indicator cleared" % label,
              not m1["dirty"], m1["dirty"])
        c.add("%s: immediate source label updated to chat override" % label,
              "Локальное переопределение для этой области" in m1["sourceText"]
              and "настройки чата" in m1["sourceText"]
              and "наследуется из глобальной" not in m1["sourceText"],
              m1["sourceText"][:240])
        c.add("%s: immediate scope stays selected chat C" % label,
              "Этот чат" in (m1["scope"] or "")
              and "чат без переопределения" in (m1["scope"] or ""),
              m1["scope"])
        check_layout(page, c, label + " own-save", mobile=width <= 430)
        page.screenshot(path=str(shots / ("pw_%s_own_save.png" % label)),
                        full_page=True)

        # History must be correct immediately without reload/reopen.
        open_history(page)
        h1 = history_snapshot(page)
        c.add("%s: immediate history panel active label is chat version" % label,
              "локальная версия чата" in (h1.get("active") or ""), h1)
        c.add("%s: immediate history panel includes new own revision" % label,
              own_rev in (h1.get("rows") or []), h1)
        if own_rev in (h1.get("rows") or []):
            page.click('[data-prompt-history-revision="%s"]' % own_rev)
            page.wait_for_selector("[data-pv-detail]", timeout=15000)
            page.wait_for_function(
                "() => !!document.querySelector('[data-pv-view-body]')",
                timeout=15000)
            page.wait_for_timeout(300)
            h1d = history_snapshot(page)
            c.add("%s: immediate history detail has saved own bytes" % label,
                  h1d.get("detailBody") == NEW_OWN_C,
                  "len=%s" % len(h1d.get("detailBody") or ""))
            page.screenshot(path=str(shots / ("pw_%s_own_save_history.png" % label)),
                            full_page=True)
        close_history(page)

        # Inherit global button behavior without reload/reopen.
        st["dialogs"].clear()
        st["requests"].clear()
        st["dialog_policy"] = [{"contains": "Наследовать глобальную версию?",
                                "accept": True}]
        page.click("[data-pv-inherit-global]")
        wait_state(page, "Наследуется глобальная версия")
        page.wait_for_timeout(800)
        dels = [r for r in st["requests"]
                if r["method"] == "DELETE"
                and r["url"].startswith("/api/config/chat/" + KEY)]
        c.add("%s: inherit after own save sends one canonical DELETE" % label,
              len(dels) == 1, dels)
        c.add("%s: inherit DELETE scoped to chat C with optimistic token" % label,
              bool(dels) and dels[0].get("chat") == str(CHAT_C)
              and "expected_updated_at=" in dels[0]["url"], dels)
        mi = snapshot(page)
        c.add("%s: inherited status after own-save inherit" % label,
              mi["state"] == "Наследуется глобальная версия", mi["state"])
        c.add("%s: inherit button hidden after own-save inherit" % label,
              mi["inherit"] is None, mi["inherit"])
        c.add("%s: inherited global prompt bytes exact" % label,
              mi["text"] == GLOBAL_TEXT and sha256_text(mi["text"]) == GLOBAL_SHA,
              {"len": mi["textLen"], "sha": sha256_text(mi["text"] or "")[:16]})
        c.add("%s: inherited source label after own-save inherit" % label,
              "Значение наследуется из глобальной конфигурации" in mi["sourceText"]
              and "Локальное переопределение" not in mi["sourceText"],
              mi["sourceText"][:240])
        c.add("%s: inherited dirty cleared after own-save inherit" % label,
              not mi["dirty"], mi["dirty"])
        v_inh = api.chat_versions(CHAT_C)
        item_inh = api.prompt_item(CHAT_C)
        state_inh = api.state()
        c.add("%s: API oracle override removed after own-save inherit" % label,
              KEY not in state_inh["chat_profiles"][str(CHAT_C)]["overrides_keys"]
              and item_inh["chat_source"] != "chat",
              {"overrides": state_inh["chat_profiles"][str(CHAT_C)]["overrides_keys"],
               "chat_source": item_inh.get("chat_source")})
        c.add("%s: API oracle effective origin global after own-save inherit" % label,
              v_inh["effective_origin"] == "global"
              and v_inh["effective_status"] == "matched"
              and v_inh["effective_content_hash"] == global_hash0,
              {k: v_inh.get(k) for k in (
                  "effective_origin", "effective_status", "effective_content_hash")})
        inh_events = [e for e in (v_inh.get("activations") or [])
                      if e.get("kind") == "chat_inherit_reset"]
        c.add("%s: API oracle own revision retained + inherit event" % label,
              own_rev in {r["revision_id"] for r in (v_inh.get("revisions") or [])}
              and bool(inh_events)
              and inh_events[0].get("revision_id") == own_rev
              and inh_events[0].get("source_label") == "переход к наследованию"
              and "собственная версия чата сохранена" in (
                  inh_events[0].get("reason_text") or ""),
              {"own_rev": own_rev, "events": [e.get("kind") for e in inh_events],
               "source_label": inh_events[0].get("source_label") if inh_events else None})
        c.add("%s: global untouched by own-save inherit" % label,
              api.prompt_item(CHAT_C)["global_value"] == global_value0
              and api.versions(KEY, None).get("effective_revision_id") == global_rev0
              and api.versions(KEY, None).get("effective_content_hash") == global_hash0,
              {"global_rev": global_rev0})

        # History after inherit: local revision retained + inherit event visible.
        open_history(page)
        h2 = history_snapshot(page)
        c.add("%s: history still lists own revision after inherit" % label,
              own_rev in (h2.get("rows") or []), h2)
        c.add("%s: history active label is global version after inherit" % label,
              "глобальная версия" in (h2.get("active") or ""), h2.get("active"))
        evtxt = show_history_events(page)
        c.add("%s: inherit event visible in history actions" % label,
              "переход к наследованию" in evtxt, evtxt[:400])

        # Restore prior own version from history (chat override only).
        page.click('[data-prompt-history-revision="%s"]' % own_rev)
        page.wait_for_selector("[data-pv-detail]", timeout=15000)
        page.wait_for_function(
            "() => !!document.querySelector('[data-pv-view-body]')",
            timeout=15000)
        page.wait_for_timeout(250)
        h2d = history_snapshot(page)
        c.add("%s: detail shows exact saved own bytes before restore" % label,
              h2d.get("detailBody") == NEW_OWN_C,
              "len=%s" % len(h2d.get("detailBody") or ""))
        st["dialogs"].clear()
        st["requests"].clear()
        st["dialog_policy"] = [{"contains": "Применить эту версию",
                                "accept": True}]
        page.click("[data-pv-row-activate]")
        wait_state(page, "Действует собственная версия чата")
        page.wait_for_timeout(800)
        acts = [r for r in st["requests"]
                if r["method"] == "POST" and "/activate" in r["url"]]
        c.add("%s: restore activation sent once to own revision" % label,
              len(acts) == 1 and own_rev in (acts[0].get("post") or ""),
              acts)
        mr = snapshot(page)
        c.add("%s: restored status is own chat version" % label,
              mr["state"] == "Действует собственная версия чата", mr["state"])
        c.add("%s: restored own text exact" % label,
              mr["text"] == NEW_OWN_C, "len=%s" % mr["textLen"])
        c.add("%s: inherit button visible again after restore" % label,
              bool(mr["inherit"]), mr["inherit"])
        c.add("%s: restored source label chat override" % label,
              "Локальное переопределение" in mr["sourceText"],
              mr["sourceText"][:200])
        c.add("%s: restored dirty cleared" % label, not mr["dirty"], mr["dirty"])
        v_res = api.chat_versions(CHAT_C)
        rollback = next((e for e in (v_res.get("activations") or [])
                         if e.get("kind") == "manual_rollback"
                         and e.get("revision_id") == own_rev), None)
        c.add("%s: API oracle restore activates chat override only" % label,
              v_res["effective_origin"] == "chat_override"
              and api.prompt_item(CHAT_C)["value"] == NEW_OWN_C
              and api.versions(KEY, None).get("effective_revision_id") == global_rev0
              and api.prompt_item(CHAT_C)["global_value"] == global_value0,
              {"origin": v_res.get("effective_origin"),
               "global_rev": api.versions(KEY, None).get("effective_revision_id")})
        c.add("%s: API oracle restore event label" % label,
              bool(rollback)
              and rollback.get("source_label") == "восстановлена сохранённая версия",
              rollback)
        if page.locator("[data-pv-panel]").count():
            page.screenshot(path=str(shots / ("pw_%s_restored_panel.png" % label)),
                            full_page=True)
        close_history(page)
        page.screenshot(path=str(shots / ("pw_%s_restored.png" % label)),
                        full_page=True)
        check_layout(page, c, label + " restored", mobile=width <= 430)

        # Own version again: inherit once more, then create own version via
        # existing editor and verify immediate state.
        st["dialogs"].clear()
        st["dialog_policy"] = [{"contains": "Наследовать глобальную версию?",
                                "accept": True}]
        page.click("[data-pv-inherit-global]")
        wait_state(page, "Наследуется глобальная версия")
        page.wait_for_timeout(500)
        page.evaluate(
            """(txt) => { const ta = document.querySelector(
                 '[data-prompt-editor] textarea'); ta.value = txt;
               ta.dispatchEvent(new Event('input', {bubbles: true})); }""",
            NEW_OWN_C_2)
        page.wait_for_timeout(250)
        st["requests"].clear()
        page.click("[data-pv-save]")
        wait_state(page, "Действует собственная версия чата", timeout=10000)
        page.wait_for_timeout(700)
        m2 = snapshot(page)
        v_own2 = api.chat_versions(CHAT_C)
        own_rev2 = v_own2.get("effective_revision_id")
        c.add("%s: own version again immediate status/button/text/dirty/source" % label,
              m2["state"] == "Действует собственная версия чата"
              and bool(m2["inherit"]) and m2["text"] == NEW_OWN_C_2
              and not m2["dirty"]
              and "Локальное переопределение" in m2["sourceText"]
              and own_rev2 and own_rev2 != own_rev,
              {"state": m2["state"], "inherit": bool(m2["inherit"]),
               "len": m2["textLen"], "dirty": m2["dirty"],
               "source": m2["sourceText"][:120], "own_rev2": own_rev2})
        c.add("%s: API oracle own version again saved as chat override" % label,
              v_own2["effective_origin"] == "chat_override"
              and api.prompt_item(CHAT_C)["value"] == NEW_OWN_C_2,
              {"origin": v_own2.get("effective_origin")})
        page.screenshot(path=str(shots / ("pw_%s_own_again.png" % label)),
                        full_page=True)

        # Global scope: no reset/inherit button, global prompt exact.
        pick_scope_ui(page, "Весь бот")
        wait_state(page, "Действует глобальная версия")
        mg = snapshot(page)
        c.add("%s: global scope status copy after closure" % label,
              mg["state"] == "Действует глобальная версия", mg["state"])
        c.add("%s: global scope text bytes unchanged after closure" % label,
              mg["text"] == GLOBAL_TEXT and sha256_text(mg["text"]) == GLOBAL_SHA,
              {"len": mg["textLen"],
               "sha": sha256_text(mg["text"] or "")[:16]})
        inherit_count = page.locator("[data-pv-inherit-global]").count()
        c.add("%s: global scope has no inherit/reset button" % label,
              inherit_count == 0 and mg["inherit"] is None,
              {"count": inherit_count})
        c.add("%s: global scope no inherit control text" % label,
              "Наследовать глобальную версию" not in page.locator("body").inner_text(),
              "button text absent")
        check_layout(page, c, label + " own-save global", mobile=width <= 430)
        page.screenshot(path=str(shots / ("pw_%s_own_save_global.png" % label)),
                        full_page=True)

        c.add("%s: no console/page errors on F-1 closure path" % label,
              not st["console_errors"] and not st["page_errors"],
              {"console": st["console_errors"], "page": st["page_errors"]})
        return c
    finally:
        ctx.close()


def edge_loading(browser, api, label, width=1440, height=900):
    c = Checks()
    api.reset()
    api.save_chat(CHAT_A, KEY, LOCAL_A)
    ctx, page, st = open_context(browser, api.base, make_init_data(OWNER_ID),
                                 CHAT_A, width, height)
    try:
        boot_and_navigate(page, api.base, CHAT_A, KEY)
        wait_state(page, "Действует собственная версия чата")
        st["requests"].clear()

        page.evaluate(
            """() => {
                const orig = window.fetch.bind(window);
                window.fetch = function(url, opts) {
                    if (String(url).indexOf('/api/config/chat/') >= 0
                        && opts && String(opts.method || '').toUpperCase() === 'DELETE') {
                        return new Promise((resolve, reject) => {
                            setTimeout(() => orig(url, opts).then(resolve, reject), 900);
                        });
                    }
                    return orig(url, opts);
                };
            }""")
        page.click("[data-pv-inherit-global]")
        page.wait_for_timeout(220)
        mid = snapshot(page)
        c.add("%s: request loading state disables inherit button" % label,
              bool(mid["inherit"]) and mid["inherit"]["disabled"]
              and "Наследование" in mid["inherit"]["text"],
              mid["inherit"])
        c.add("%s: loading state disables save/discard" % label,
              mid["save"]["disabled"] and mid["discard"]["disabled"],
              {"save": mid["save"], "discard": mid["discard"]})
        c.add("%s: loading state keeps current status until server response" % label,
              mid["state"] == "Действует собственная версия чата",
              mid["state"])
        c.add("%s: loading state has no false error/success alert" % label,
              mid["inline"] is None and not mid["panelOpen"],
              mid["inline"])
        wait_state(page, "Наследуется глобальная версия")
        page.wait_for_timeout(500)
        dels = [r for r in st["requests"]
                if r["method"] == "DELETE" and "/api/config/chat/" in r["url"]]
        c.add("%s: delayed inherit completes with single canonical request" % label,
              len(dels) == 1, dels)
        m = snapshot(page)
        c.add("%s: delayed inherit ends in inherited state" % label,
              m["state"] == "Наследуется глобальная версия"
              and m["inherit"] is None, m["state"])
        c.add("%s: delayed inherit has no page errors" % label,
              not st["page_errors"], st["page_errors"])
        return c
    finally:
        ctx.close()


def edge_409(browser, api, label, width=1440, height=900):
    c = Checks()
    api.reset()
    api.save_chat(CHAT_A, KEY, LOCAL_A)
    local_rev = api.chat_versions(CHAT_A)["effective_revision_id"]
    ctx, page, st = open_context(browser, api.base, make_init_data(OWNER_ID),
                                 CHAT_A, width, height)
    try:
        boot_and_navigate(page, api.base, CHAT_A, KEY)
        wait_state(page, "Действует собственная версия чата")
        # unsaved draft + external edit -> stale optimistic token
        page.evaluate(
            """() => { const ta = document.querySelector(
                 '[data-prompt-editor] textarea');
               ta.value = ta.value + '\\nМОЙ ЧЕРНОВИК';
               ta.dispatchEvent(new Event('input', {bubbles: true})); }""")
        page.wait_for_timeout(250)
        md0 = snapshot(page)
        c.add("%s: 409 setup dirty draft shown" % label,
              md0["dirty"] and "МОЙ ЧЕРНОВИК" in (md0["text"] or ""),
              {"dirty": md0["dirty"]})
        api.save_chat(CHAT_A, KEY, LOCAL_A_2)
        v_before = api.chat_versions(CHAT_A)
        events_before = [e.get("kind") for e in (v_before.get("activations") or [])]
        global_before = api.versions(KEY, None).get("effective_content_hash")
        st["requests"].clear()
        st["responses"].clear()
        st["dialogs"].clear()
        st["dialog_policy"] = [
            {"contains": "Наследовать глобальную версию?", "accept": True},
            {"contains": "Действующий текст промпта изменён", "accept": False},
            {"contains": "Есть несохранённые изменения", "accept": False},
        ]
        page.click("[data-pv-inherit-global]")
        try:
            page.wait_for_selector("[data-pv-inline-result]", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(900)
        m = snapshot(page)
        c.add("%s: 409 keeps local state and draft without false success" % label,
              m["state"] == "Действует собственная версия чата"
              and "МОЙ ЧЕРНОВИК" in (m["text"] or "")
              and m["dirty"] and m["inherit"] is not None
              and not m["panelOpen"],
              {"state": m["state"], "dirty": m["dirty"],
               "panelOpen": m["panelOpen"],
               "tail": (m["text"] or "")[-20:]})
        c.add("%s: 409 preserves local source label" % label,
              "Локальное переопределение" in m["sourceText"],
              m["sourceText"][:180])
        c.add("%s: 409 effective server text refreshed to external edit" % label,
              LOCAL_A_2 in (m["effectiveDetail"] or "")
              and "МОЙ ЧЕРНОВИК" not in (m["effectiveDetail"] or ""),
              {"eff_len": len(m["effectiveDetail"] or "")})
        dels = [r for r in st["requests"]
                if r["method"] == "DELETE"
                and r["url"].startswith("/api/config/chat/" + KEY)]
        c.add("%s: 409 sent exactly one canonical DELETE" % label,
              len(dels) == 1, dels)
        resps = [r for r in st["responses"] if r["method"] == "DELETE"]
        c.add("%s: 409 response observed from server" % label,
              any(r["status"] == 409 for r in resps), resps)
        # F-2: inline visible alert in active editor with history panel closed.
        il = m["inline"]
        c.add("%s: F-2 inline alert present while history panel closed" % label,
              bool(il) and not m["panelOpen"], il)
        c.add("%s: F-2 inline alert role=alert/live" % label,
              bool(il) and il["role"] == "alert"
              and il["live"] == "assertive", il)
        c.add("%s: F-2 inline alert visible in viewport and not clipped" % label,
              bool(il) and il["visible"] and il["insideX"] and not il["clipped"],
              il)
        c.add("%s: F-2 inline alert message actionable" % label,
              bool(il) and "Конфликт" in il["text"]
              and "переопределение чата изменено в другом окне" in il["text"]
              and "Данные обновлены" in il["text"]
              and "проверьте черновик и повторите" in il["text"]
              and "не изменилось" in il["text"],
              (il or {}).get("text", "")[:320])
        c.add("%s: F-2 inline alert dismiss accessible" % label,
              bool(il) and il.get("dismiss")
              and il["dismiss"]["ariaLabel"] == "Скрыть сообщение"
              and il["dismiss"]["title"] == "Скрыть сообщение"
              and il["dismiss"]["rect"]["w"] >= 20
              and il["dismiss"]["rect"]["h"] >= 20,
              (il or {}).get("dismiss"))
        if width <= 430:
            c.add("%s: F-2 inline alert dismiss touch target >=43px" % label,
                  bool(il) and il.get("dismiss")
                  and il["dismiss"]["rect"]["h"] >= 43,
                  (il or {}).get("dismiss"))
        c.add("%s: 409 no extra replace dialog" % label,
              len(st["dialogs"]) == 1
              and "Наследовать глобальную версию?" in st["dialogs"][0]
              and not any("Действующий текст промпта изменён" in d
                          for d in st["dialogs"]),
              st["dialogs"])
        v = api.chat_versions(CHAT_A)
        events_after = [e.get("kind") for e in (v.get("activations") or [])]
        c.add("%s: 409 preserves server override and writes no partial change" % label,
              api.prompt_item(CHAT_A)["value"] == LOCAL_A_2
              and KEY in api.state()["chat_profiles"][str(CHAT_A)]["overrides_keys"]
              and v["effective_origin"] == "chat_override"
              and v["effective_content_hash"] == sha256_text(LOCAL_A_2)[:12]
              and events_after == events_before
              and api.versions(KEY, None).get("effective_content_hash") == global_before,
              {"origin": v.get("effective_origin"),
               "events_before": events_before, "events_after": events_after,
               "value_matches_external": api.prompt_item(CHAT_A)["value"] == LOCAL_A_2})
        page.screenshot(path=str(shots_for(api) / (
            "pw_%s_409_conflict.png" % label.replace(" ", "_"))),
            full_page=True)
        # Dismiss alert, draft remains; discard clears draft guard.
        page.click("[data-pv-inline-result-dismiss]")
        page.wait_for_timeout(250)
        m_dis = snapshot(page)
        c.add("%s: inline alert dismiss removes it" % label,
              m_dis["inline"] is None and not m_dis["panelOpen"],
              m_dis["inline"])
        c.add("%s: dismiss keeps draft/state preserved" % label,
              "МОЙ ЧЕРНОВИК" in (m_dis["text"] or "") and m_dis["dirty"]
              and m_dis["state"] == "Действует собственная версия чата",
              {"dirty": m_dis["dirty"], "state": m_dis["state"]})
        page.click("[data-pv-discard]")
        page.wait_for_timeout(350)
        m_disc = snapshot(page)
        c.add("%s: discard after 409 restores server text and clears dirty" % label,
              m_disc["text"] == LOCAL_A_2 and not m_disc["dirty"]
              and m_disc["state"] == "Действует собственная версия чата",
              {"dirty": m_disc["dirty"], "len": m_disc["textLen"]})
        c.add("%s: 409 produced no pageerror" % label,
              not st["page_errors"], st["page_errors"])
        unexpected_console = [x for x in st["console_errors"]
                              if "Failed to load resource" not in x.get("text", "")]
        c.add("%s: 409 no unexpected console errors" % label,
              not unexpected_console, unexpected_console)
        return c
    finally:
        ctx.close()


def edge_404(browser, api, label, width=1440, height=900):
    c = Checks()
    api.reset()
    api.save_chat(CHAT_A, KEY, LOCAL_A)
    ctx, page, st = open_context(browser, api.base, make_init_data(OWNER_ID),
                                 CHAT_A, width, height)
    try:
        boot_and_navigate(page, api.base, CHAT_A, KEY)
        wait_state(page, "Действует собственная версия чата")
        rr = api.inherit_api(CHAT_A, KEY)
        c.add("%s: external inherit removed override (setup)" % label,
              rr.status_code == 200, rr.status_code)
        v_before = api.chat_versions(CHAT_A)
        events_before = [e.get("kind") for e in (v_before.get("activations") or [])]
        st["dialogs"].clear()
        st["requests"].clear()
        st["responses"].clear()
        st["dialog_policy"] = [{"contains": "Наследовать глобальную версию?",
                                "accept": True}]
        page.click("[data-pv-inherit-global]")
        wait_state(page, "Наследуется глобальная версия")
        try:
            page.wait_for_selector("[data-pv-inline-result]", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(700)
        m = snapshot(page)
        c.add("%s: 404 path ends in true inherited state/global text" % label,
              m["state"] == "Наследуется глобальная версия"
              and m["inherit"] is None and m["text"] == GLOBAL_TEXT
              and not m["dirty"] and not m["panelOpen"],
              {"state": m["state"], "len": m["textLen"]})
        c.add("%s: 404 source label updated to global inheritance" % label,
              "Значение наследуется из глобальной конфигурации" in m["sourceText"],
              m["sourceText"][:180])
        il = m["inline"]
        c.add("%s: F-2 404 inline alert present/role/visible" % label,
              bool(il) and il["role"] == "alert" and il["visible"]
              and il["insideX"] and not il["clipped"], il)
        c.add("%s: 404 inline alert explains override already absent" % label,
              bool(il) and "Переопределение уже отсутствует" in il["text"]
              and "чат наследует глобальную версию" in il["text"],
              (il or {}).get("text", "")[:240])
        resps = [r for r in st["responses"] if r["method"] == "DELETE"]
        c.add("%s: 404 server response observed" % label,
              any(r["status"] == 404 for r in resps), resps)
        c.add("%s: 404 no extra replace dialog" % label,
              len(st["dialogs"]) == 1, st["dialogs"])
        v_after = api.chat_versions(CHAT_A)
        events_after = [e.get("kind") for e in (v_after.get("activations") or [])]
        c.add("%s: 404 writes no extra server state" % label,
              events_after == events_before
              and v_after["effective_origin"] == "global", 
              {"before": events_before, "after": events_after})
        page.screenshot(path=str(shots_for(api) / (
            "pw_%s_404_absent.png" % label.replace(" ", "_"))),
            full_page=True)
        page.click("[data-pv-inline-result-dismiss]")
        page.wait_for_timeout(250)
        c.add("%s: 404 inline alert dismissible" % label,
              snapshot(page)["inline"] is None, snapshot(page)["inline"])
        c.add("%s: 404 produced no pageerror" % label,
              not st["page_errors"], st["page_errors"])

        # 404 with unsaved draft while history closed: draft preserved,
        # state reflects global inheritance, effective detail is global.
        api.save_chat(CHAT_A, KEY, LOCAL_A)
        page.reload(wait_until="load")
        page.wait_for_function(
            "() => window.__adminbotVm && window.__adminbotVm.me "
            "&& window.__adminbotVm.modules && window.__adminbotVm.modules.length > 0",
            timeout=25000)
        boot_and_navigate(page, api.base, CHAT_A, KEY)
        wait_state(page, "Действует собственная версия чата")
        page.evaluate(
            """() => { const ta = document.querySelector(
                 '[data-prompt-editor] textarea');
               ta.value = ta.value + '\\nЧЕРНОВИК ПРИ 404';
               ta.dispatchEvent(new Event('input', {bubbles: true})); }""")
        page.wait_for_timeout(250)
        rr2 = api.inherit_api(CHAT_A, KEY)
        c.add("%s: 404-dirty setup external inherit 200" % label,
              rr2.status_code == 200, rr2.status_code)
        st["dialogs"].clear()
        st["dialog_policy"] = [
            {"contains": "Наследовать глобальную версию?", "accept": True},
            {"contains": "Действующий текст промпта изменён", "accept": False},
            {"contains": "Есть несохранённые изменения", "accept": False},
        ]
        page.click("[data-pv-inherit-global]")
        wait_state(page, "Наследуется глобальная версия")
        try:
            page.wait_for_selector("[data-pv-inline-result]", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(800)
        md = snapshot(page)
        c.add("%s: 404 with draft preserves draft and shows inherited state" % label,
              md["state"] == "Наследуется глобальная версия"
              and "ЧЕРНОВИК ПРИ 404" in (md["text"] or "")
              and md["dirty"] and md["inline"] is not None
              and md["inline"]["role"] == "alert" and md["inline"]["visible"]
              and not md["panelOpen"],
              {"state": md["state"], "dirty": md["dirty"],
               "inline": bool(md["inline"]), "panelOpen": md["panelOpen"]})
        c.add("%s: 404 with draft effective server detail is global" % label,
              md["effectiveDetail"] == GLOBAL_TEXT,
              {"eff_len": len(md["effectiveDetail"] or "")})
        c.add("%s: 404 with draft no extra replace dialog" % label,
              len(st["dialogs"]) == 1, st["dialogs"])
        page.screenshot(path=str(shots_for(api) / (
            "pw_%s_404_draft.png" % label.replace(" ", "_"))),
            full_page=True)
        c.add("%s: 404-dirty produced no pageerror" % label,
              not st["page_errors"], st["page_errors"])
        return c
    finally:
        ctx.close()


def second_key_ui(browser, api, label, width=1440, height=900):
    c = Checks()
    api.reset()
    # second supported chat prompt key: create global value then local override
    api.save_global(SECOND_KEY, "ГЛОБАЛЬНАЯ ВЕРСИЯ РАССКАЗЧИКА\nОБЪЁМ: до {max_symbols} символов.")
    api.save_chat(CHAT_A, SECOND_KEY, SECOND_LOCAL)
    local_rev = api.versions(SECOND_KEY, CHAT_A)["effective_revision_id"]
    ctx, page, st = open_context(browser, api.base, make_init_data(OWNER_ID),
                                 CHAT_A, width, height)
    try:
        boot_and_navigate(page, api.base, CHAT_A, SECOND_KEY)
        wait_state(page, "Действует собственная версия чата")
        m = snapshot(page)
        c.add("%s: second prompt key local status/button/text" % label,
              m["state"] == "Действует собственная версия чата"
              and m["inherit"] is not None
              and m["text"] == SECOND_LOCAL
              and m["promptKey"] == SECOND_KEY,
              {"state": m["state"], "key": m["promptKey"],
               "len": m["textLen"]})
        check_layout(page, c, label + " second-key", mobile=width <= 430)
        page.screenshot(path=str(shots_for(api) / ("pw_%s_second_key_local.png" % label.replace(" ", "_"))),
                        full_page=True)
        st["dialog_policy"] = [{"contains": "Наследовать глобальную версию?",
                                "accept": True}]
        page.click("[data-pv-inherit-global]")
        wait_state(page, "Наследуется глобальная версия")
        page.wait_for_timeout(600)
        mi = snapshot(page)
        c.add("%s: second prompt key inherits global" % label,
              mi["state"] == "Наследуется глобальная версия"
              and mi["inherit"] is None
              and "ГЛОБАЛЬНАЯ ВЕРСИЯ РАССКАЗЧИКА" in (mi["text"] or ""),
              {"state": mi["state"], "len": mi["textLen"]})
        v = api.versions(SECOND_KEY, CHAT_A)
        c.add("%s: second prompt key API/history preserved" % label,
              v["effective_origin"] == "global"
              and local_rev in {r["revision_id"] for r in (v.get("revisions") or [])}
              and any(e.get("kind") == "chat_inherit_reset"
                      for e in (v.get("activations") or [])),
              {"origin": v.get("effective_origin"),
               "revs": [r["revision_id"] for r in (v.get("revisions") or [])]})
        return c
    finally:
        ctx.close()


def shots_for(api):
    # module-level set in main
    return SHOTS_DIR


SHOTS_DIR = HERE.parent / "shots"


def main():
    global SHOTS_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:47841")
    ap.add_argument("--shots", default=str(SHOTS_DIR))
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    SHOTS_DIR = Path(args.shots)
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    api = Api(args.base)
    views = [(1440, 900, "1440x900"), (1280, 900, "1280x900"),
             (390, 844, "390x844"), (320, 640, "320x640")]
    results = {}
    all_checks = []
    all_findings = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width, height, label in views:
            c, meta = core_view(browser, api, SHOTS_DIR, width, height, label)
            checks = c.items
            findings = c.findings
            all_findings.extend(findings)
            # save-own check on each width
            c2 = save_own_from_inherited(browser, api, SHOTS_DIR, width, height, label)
            checks += c2.items
            all_findings.extend(c2.findings)
            # edge cases on desktop 1440 and mobile 390
            if label in ("1440x900", "390x844"):
                for fn, name in ((edge_loading, "loading"), (edge_409, "409"),
                                 (edge_404, "404")):
                    ce = fn(browser, api, label + " " + name, width, height)
                    checks += ce.items
                    all_findings.extend(ce.findings)
                cs = second_key_ui(browser, api, label + " second-key", width, height)
                checks += cs.items
                all_findings.extend(cs.findings)
            results[label] = {"checks": checks, "meta": meta}
            all_checks.extend(checks)
            failed_v = [x for x in checks if not x["ok"]]
            print("%s: %d checks, %d failed, %d findings" % (
                label, len(checks), len(failed_v), len(findings)))
            for x in failed_v:
                print("  FAIL[%s] %s: %s" % (label, x["name"],
                                            str(x["details"])[:240]))
        browser.close()
    failed = [x for x in all_checks if not x["ok"]]
    out = {
        "base": args.base,
        "candidate_source_commit": "23bfdfccfc0fed478d4ca7fde7fb059ec2981d68",
        "evidence_branch_head": "19b3e74cd0b0469b862f1256c08ece72e6cedba6",
        "global_prompt_len": len(GLOBAL_TEXT),
        "global_prompt_sha256": GLOBAL_SHA,
        "total_checks": len(all_checks),
        "failed_checks": len(failed),
        "failures": failed,
        "findings": all_findings,
        "views": results,
    }
    if args.json:
        Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    print("TOTAL=%d FAILED=%d FINDINGS=%d" % (
        out["total_checks"], out["failed_checks"], len(all_findings)))
    for f in all_findings:
        print("FINDING[%s] %s: %s" % (f["severity"], f["area"], f["text"]))
    for x in failed:
        print("FAIL:", x["name"], x["details"][:300])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
