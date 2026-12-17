# -*- coding: utf-8 -*-
"""Rendered UI check for prompt-library inheritance (playwright, local stub API).

Covers the actual checkout web/index.html + web/app.js:
  * checkup prompt editor in chat scope shows «Действует собственная версия
    чата» and the «Наследовать глобальную версию» button;
  * clicking the button sends the canonical DELETE /api/config/chat/{key}
    with expected_updated_at, removes the local override, updates the editor
    text/source/status to «Наследуется глобальная версия»;
  * the local version remains in history and can be restored from history,
    making the chat override active again without touching global;
  * conflict 409 keeps draft/server state and surfaces an inline alert even
    when the history panel is closed (F-2);
  * creating/saving an own version from an inherited chat updates the card
    status/text/button immediately without reload (F-1);
  * global scope has no inherit button;
  * desktop and mobile views have no horizontal overflow / console errors.

Run:
  /scratch/oc-abvenv312/bin/python tests/ui_prompt_inheritance_e2e.py \
      --shots evidence/prompt-library-inheritance-checkup-01/rendered \
      --json evidence/prompt-library-inheritance-checkup-01/rendered/render-ui.json \
      --candidate <sha>
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tests"))
os.chdir(REPO)

import ui_prompt_version_card_e2e as E  # noqa: E402
from services.module_registry import registry_for_frontend  # noqa: E402

MODULES_DTO = registry_for_frontend({})

KEY = "prompts.checkup_system_prompt"
CHAT_A = E.CHAT_A
LOCAL_REV = "rev-002"
LOCAL_TEXT = "ЛОКАЛЬНЫЙ ТЕКСТ ЧЕКАПА ДЛЯ РЕНДЕР-ПРОВЕРКИ"
GLOBAL_TEXT = "ГЛОБАЛЬНЫЙ ТЕКСТ ЧЕКАПА ДЛЯ РЕНДЕР-ПРОВЕРКИ"
OWN_TEXT = "НОВАЯ СОБСТВЕННАЯ ВЕРСИЯ ЧАТА ИЗ РЕДАКТОРА"


def _send(route, payload, status=200):
    route.fulfill(status=status, content_type="application/json",
                  body=json.dumps(payload, ensure_ascii=False))


def _base_versions(url, key):
    data = E._versions_payload(url, key)
    if E.STATE.get("inherited"):
        data = copy.deepcopy(data)
        data.update({
            "effective_origin": "global",
            "effective_origin_label": "глобальная версия",
            "effective_content_hash": "globalhash0000",
            "effective_revision_id": "rev-global",
            "effective_status": "matched",
            "effective_status_label":
                "Действующий текст совпадает с сохранённой версией",
            "active": None,
        })
        for row in data.get("revisions") or []:
            if row.get("status") == "active":
                row["status"] = "inactive"
                row["status_label"] = "неактивная"
        if E.STATE.get("inherit_event"):
            ev = copy.deepcopy(E.STATE["inherit_event"])
            data["activations"] = [ev] + list(data.get("activations") or [])
    return data


def _config_payload(url):
    payload = copy.deepcopy(E.M._stub_for(url))
    inherited = bool(E.STATE.get("inherited"))
    own = E.STATE.get("own_text")
    if inherited:
        effective_text = GLOBAL_TEXT
    else:
        effective_text = own if own else LOCAL_TEXT
    for item in payload.get("items") or []:
        if item.get("key") == KEY:
            item["value"] = effective_text
            item["effective_value"] = effective_text
            item["global_value"] = GLOBAL_TEXT
            item["chat_source"] = "" if inherited else "chat"
            item["source"] = "global" if inherited else "chat"
    payload["updated_at"] = E.STATE.get("updated_at",
                                        "2026-12-15T10:00:00+00:00")
    payload["chat_id"] = CHAT_A
    payload["modules"] = copy.deepcopy(MODULES_DTO)
    return payload


def make_handler(log):
    base = E.make_api_handler()

    def handler(route):
        req = route.request
        url = req.url
        path = url.split("?")[0]
        method = req.method
        if path.endswith("/api/config/chat/" + KEY) and method == "DELETE":
            if E.STATE.get("conflict_once"):
                E.STATE["conflict_once"] = False
                E.STATE["updated_at"] = "2026-12-15T10:02:00+00:00"
                log.append({"method": method, "path": path, "url": url,
                            "chat": req.headers.get("x-chat-id"),
                            "conflict": True})
                return _send(route, {"detail": {
                    "code": "conflict",
                    "message": "переопределение чата изменено в другом "
                               "окне — обновите данные",
                    "current_updated_at": E.STATE["updated_at"],
                    "conflicting": [{"key": KEY}],
                    "applied": []}}, status=409)
            log.append({"method": method, "path": path, "url": url,
                        "chat": req.headers.get("x-chat-id")})
            E.STATE["inherited"] = True
            E.STATE["updated_at"] = "2026-12-15T10:05:00+00:00"
            E.STATE["inherit_event"] = {
                "activation_id": 500, "kind": "chat_inherit_reset",
                "outcome": "recorded", "revision_id": LOCAL_REV,
                "scope": "chat", "chat_id": CHAT_A, "release_id": "",
                "actor": "77", "detail_code": "chat_override_removed",
                "created_at": "2026-12-15T10:05:00+00:00",
                "source": "restored",
                "source_label": "переход к наследованию",
                "status": "event", "status_label": "событие",
                "actionable": True,
                "reason_text": "Чат перешёл к наследованию глобальной версии; "
                               "собственная версия чата сохранена в истории.",
                "body_available": True,
            }
            return _send(route, {
                "reset": KEY, "chat_id": CHAT_A,
                "prompt_snapshot": {"key": KEY, "revision_id": LOCAL_REV},
                "journal": "chat_inherit_reset", "inherits_global": True,
                "updated_at": "2026-12-15T10:05:00+00:00",
            })
        if path.endswith("/api/config") and method == "POST":
            try:
                body = json.loads(req.post_data or "{}")
            except Exception:  # noqa: BLE001
                body = {}
            log.append({"method": method, "path": path, "chat":
                        req.headers.get("x-chat-id"), "body": body})
            own = None
            for item in body.get("items") or []:
                if item.get("key") == KEY:
                    own = str(item.get("value") or "")
            if own is not None:
                E.STATE["inherited"] = False
                E.STATE["own_text"] = own
                E.STATE["updated_at"] = "2026-12-15T10:20:00+00:00"
            return _send(route, {
                "ok": True, "applied": [KEY], "skipped_same": [],
                "rejected": [], "journal_recorded": True,
                "prompt_snapshots": [{"key": KEY, "revision_id": "rev-own"}],
                "updated_at": E.STATE["updated_at"],
            })
        if path.endswith("/api/prompts/" + KEY + "/activate") and method == "POST":
            try:
                body = json.loads(req.post_data or "{}")
            except Exception:  # noqa: BLE001
                body = {}
            log.append({"method": method, "path": path, "body": body})
            E.STATE["inherited"] = False
            E.STATE["updated_at"] = "2026-12-15T10:10:00+00:00"
            return _send(route, {
                "applied": True, "revision_id": body.get("revision_id"),
                "outcome": "applied", "reason_text": "",
                "activation_kind": "manual_rollback",
            })
        if path.endswith("/versions"):
            key = path.split("/api/prompts/", 1)[1][: -len("/versions")]
            return _send(route, _base_versions(url, key))
        if path.endswith("/api/config") and method == "GET":
            return _send(route, _config_payload(url))
        return base(route)
    return handler


def _snapshot(page, shots, name):
    if not shots:
        return
    os.makedirs(shots, exist_ok=True)
    page.screenshot(path=os.path.join(shots, name + ".png"),
                    full_page=True)


def run_view(browser, width, height, label, shots):
    checks = []
    errors = []
    dialogs = []
    log = []
    E.STATE["inherited"] = False
    E.STATE["inherit_event"] = None
    E.STATE["own_text"] = None
    E.STATE["conflict_once"] = False
    E.STATE["updated_at"] = "2026-12-15T10:00:00+00:00"
    E.STATE["revisions"] = E.build_revisions()
    E.STATE["activations"] = E.build_activations()
    E.STATE["active"] = LOCAL_REV

    ctx = browser.new_context(viewport={"width": width, "height": height},
                              is_mobile=width <= 430, has_touch=width <= 430)
    ctx.route("**/api/**", make_handler(log))
    ctx.route("**/static/vendor/telegram-web-app.js",
              lambda route: route.fulfill(
                  status=200, content_type="application/javascript",
                  body=E.sdk_stub(height)))
    ctx.add_init_script(
        "try { localStorage.setItem('adminbot.active_chat_id', '%d'); }"
        " catch (e) {}" % CHAT_A)
    page = ctx.new_page()
    page.set_default_timeout(20000)
    page.on("dialog", lambda d: (dialogs.append(d.message or ""), d.accept()))
    page.on("console", lambda m: errors.append(m.text)
            if m.type == "error" and "favicon" not in m.text.lower()
            and "Failed to load resource" not in m.text else None)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))

    def check(cond, msg):
        checks.append({"ok": bool(cond), "msg": msg})
        if not cond:
            errors.append(msg)

    try:
        page.goto(E.BASE + "/#/", wait_until="load")
        page.wait_for_selector("header.header-sticky", state="visible")
        page.wait_for_timeout(700)
        target = page.evaluate(r"""
            () => {
              const vm = window.__adminbotVm;
              const mods = vm.modules || [];
              const m = mods.find((x) => x.id === 'mod_checkup');
              if (!m) return {err: 'no module', mods: mods.slice(0,10).map(x=>x.id)};
              const items = vm.workspacePromptItems(m);
              const it = items.find((x) => x.key === 'prompts.checkup_system_prompt')
                || items[0];
              if (!it) return {err: 'no prompt', items: items.length, cfg: vm.configItems.length};
              const slug = vm.routeSlugOf(m);
              const route = '#/ai/prompts/' + slug
                + (it.stage ? '/' + it.stage : '')
                + '/' + encodeURIComponent(it.key);
              vm.navigateTo(route);
              return {key: it.key, route: route, slug: slug};
            }
        """)
        check(target and target.get("key") == KEY,
              "checkup prompt editor route opened: %r" % (target,))
        page.wait_for_selector("[data-prompt-editor]", state="visible")
        page.wait_for_function(
            "() => ((document.querySelector('[data-pv-state]') || {})"
            ".textContent || '').indexOf('Действует собственная версия чата')"
            " >= 0", timeout=15000)
        local = page.evaluate(r"""
            () => {
              const ed = document.querySelector('[data-prompt-editor]');
              const btn = ed.querySelector('[data-pv-inherit-global]');
              const ta = ed.querySelector('textarea');
              return {
                state: ((ed.querySelector('[data-pv-state]') || {})
                  .textContent || '').trim(),
                inherit: btn ? (btn.textContent || '').replace(/\s+/g,' ').trim() : '',
                enabled: !!(btn && !btn.disabled),
                btnH: btn ? Math.round(btn.getBoundingClientRect().height) : 0,
                text: ta ? ta.value : '',
                hscroll: document.documentElement.scrollWidth - window.innerWidth,
              };
            }
        """)
        check("Действует собственная версия чата" in local["state"],
              "chat override status shown: %r" % (local["state"],))
        check("Наследовать глобальную версию" in local["inherit"],
              "inherit button label shown: %r" % (local["inherit"],))
        check(local["enabled"], "inherit button is enabled for local override")
        check(LOCAL_TEXT in (local["text"] or ""),
              "local version text shown in editor: %r" % (local["text"][:80],))
        if label == "mobile":
            check(local["btnH"] >= 43,
                  "inherit button touch target >=44px on mobile: %s"
                  % local["btnH"])
        check(local["hscroll"] <= 1,
              "no horizontal overflow before inherit (%s): %s"
              % (label, local["hscroll"]))
        _snapshot(page, shots, "inherit_local_%s" % label)

        # F-2: 409 conflict with a dirty draft must be visible inline in the
        # active editor (history closed), keep the draft and never write.
        page.evaluate(r"""
            () => {
              const ta = document.querySelector('[data-prompt-editor] textarea');
              ta.value = ta.value + '\nМОЙ ЧЕРНОВИК';
              ta.dispatchEvent(new Event('input', {bubbles: true}));
            }
        """)
        page.wait_for_timeout(250)
        E.STATE["conflict_once"] = True
        dialogs.clear()
        page.click("[data-pv-inherit-global]")
        page.wait_for_timeout(1400)
        conflict_ui = page.evaluate(r"""
            () => {
              const ed = document.querySelector('[data-prompt-editor]');
              const ta = ed.querySelector('textarea');
              const inline = document.querySelector('[data-pv-inline-result]');
              const ir = inline ? inline.getBoundingClientRect() : null;
              return {
                state: ((ed.querySelector('[data-pv-state]') || {})
                  .textContent || '').trim(),
                inheritBtn: !!ed.querySelector('[data-pv-inherit-global]'),
                text: ta ? ta.value : '',
                dirty: !!document.querySelector('[data-pv-dirty]'),
                panelOpen: !!document.querySelector('[data-pv-panel]'),
                inline: inline ? (inline.textContent || '')
                  .replace(/\s+/g, ' ').trim() : '',
                inlineRole: inline ? inline.getAttribute('role') : '',
                inlineVisible: !!(ir && ir.width > 0 && ir.height > 0
                  && ir.top >= 0 && ir.bottom <= window.innerHeight),
              };
            }
        """)
        conflict_del = [x for x in log
                        if x.get("method") == "DELETE" and x.get("conflict")]
        check(len(conflict_del) == 1,
              "409 conflict request sent once: %r" % (conflict_del,))
        check("Действует собственная версия чата" in conflict_ui["state"],
              "409 keeps local server state: %r" % (conflict_ui["state"],))
        check(conflict_ui["inheritBtn"],
              "409 keeps inherit button visible")
        check("МОЙ ЧЕРНОВИК" in (conflict_ui["text"] or ""),
              "409 keeps unsaved draft in editor")
        check(conflict_ui["dirty"], "409 keeps dirty indicator")
        check(not conflict_ui["panelOpen"], "history panel stays closed")
        check("Конфликт" in conflict_ui["inline"]
              and "не изменилось" in conflict_ui["inline"]
              and "повторите" in conflict_ui["inline"],
              "409 error visible inline in active editor: %r"
              % (conflict_ui["inline"][:240],))
        check(conflict_ui["inlineRole"] == "alert",
              "inline conflict surfaced as alert: %r"
              % (conflict_ui["inlineRole"],))
        check(conflict_ui["inlineVisible"],
              "inline conflict alert visible in viewport: %r"
              % (conflict_ui,))
        check(len(dialogs) == 1 and "Наследовать глобальную версию?" in dialogs[0],
              "409 does not trigger a draft-replacing dialog: %r" % (dialogs,))
        _snapshot(page, shots, "inherit_conflict_%s" % label)
        page.click("[data-pv-inline-result-dismiss]")
        page.wait_for_timeout(200)
        check(page.evaluate(
            "() => !document.querySelector('[data-pv-inline-result]')"),
            "inline conflict alert dismissible")
        page.click("[data-pv-discard]")
        page.wait_for_timeout(300)
        check(page.evaluate(
            "() => !document.querySelector('[data-pv-dirty]')"),
            "discard after conflict clears draft guard")
        E.STATE["conflict_once"] = False
        log.clear()

        # Dirty draft: confirmation must warn that the unsaved text will be
        # replaced, and after confirmation the editor shows the global text.
        page.evaluate(r"""
            () => {
              const ta = document.querySelector('[data-prompt-editor] textarea');
              ta.value = ta.value + '\nНЕСОХРАНЁННЫЙ ЧЕРНОВИК';
              ta.dispatchEvent(new Event('input', {bubbles: true}));
            }
        """)
        page.wait_for_timeout(300)
        dialogs.clear()
        page.click("[data-pv-inherit-global]")
        page.wait_for_function(
            "() => ((document.querySelector('[data-pv-state]') || {})"
            ".textContent || '').indexOf('Наследуется глобальная версия')"
            " >= 0", timeout=15000)
        page.wait_for_timeout(500)
        inherited = page.evaluate(r"""
            () => {
              const ed = document.querySelector('[data-prompt-editor]');
              const ta = ed.querySelector('textarea');
              return {
                state: ((ed.querySelector('[data-pv-state]') || {})
                  .textContent || '').trim(),
                inheritBtn: !!ed.querySelector('[data-pv-inherit-global]'),
                text: ta ? ta.value : '',
                hscroll: document.documentElement.scrollWidth - window.innerWidth,
              };
            }
        """)
        dels = [x for x in log if x.get("method") == "DELETE"]
        check(len(dels) == 1, "one canonical DELETE inherit request: %r" % (dels,))
        check(dels and dels[0].get("chat") == str(CHAT_A),
              "DELETE explicitly scoped to selected chat: %r" % (dels,))
        check(dels and "expected_updated_at=" in (dels[0].get("url") or ""),
              "DELETE carries optimistic token: %r" % (dels,))
        check("Наследуется глобальная версия" in inherited["state"],
              "inherited status shown: %r" % (inherited["state"],))
        check(not inherited["inheritBtn"], "inherit button hidden after inherit")
        check(GLOBAL_TEXT in (inherited["text"] or ""),
              "editor text switched to global prompt: %r"
              % ((inherited["text"] or "")[:80],))
        check(inherited["hscroll"] <= 1,
              "no horizontal overflow (%s): %s" % (label, inherited["hscroll"]))
        check(any("Несохранённые изменения" in d for d in dialogs),
              "dirty draft warning shown before inherit: %r" % (dialogs,))
        check("НЕСОХРАНЁННЫЙ ЧЕРНОВИК" not in (inherited["text"] or ""),
              "unsaved draft replaced by inherited global text")
        _snapshot(page, shots, "inherit_inherited_%s" % label)

        # Reopen the same editor via its route: inherited state persists
        # from the API, not from local component state.
        page.goto(E.BASE + "/" + target["route"], wait_until="load")
        page.wait_for_selector("header.header-sticky", state="visible")
        page.wait_for_selector("[data-prompt-editor]", state="visible")
        page.wait_for_function(
            "() => ((document.querySelector('[data-pv-state]') || {})"
            ".textContent || '').indexOf('Наследуется глобальная версия')"
            " >= 0", timeout=15000)
        page.wait_for_timeout(400)
        reloaded = page.evaluate(r"""
            () => {
              const ed = document.querySelector('[data-prompt-editor]');
              const ta = ed ? ed.querySelector('textarea') : null;
              return {
                state: ((ed && ed.querySelector('[data-pv-state]') || {})
                  .textContent || '').trim(),
                inheritBtn: !!(ed && ed.querySelector('[data-pv-inherit-global]')),
                text: ta ? ta.value : '',
              };
            }
        """)
        check("Наследуется глобальная версия" in reloaded["state"],
              "inherited status persists after editor reload: %r"
              % (reloaded,))
        check(not reloaded["inheritBtn"],
              "inherit button hidden after editor reload")
        check(GLOBAL_TEXT in (reloaded["text"] or ""),
              "global text persists after editor reload: %r"
              % ((reloaded["text"] or "")[:80],))

        # History: local version remains, inheritance event is visible.
        page.click("[data-prompt-history-toggle]")
        page.wait_for_selector("[data-pv-panel]", state="visible")
        page.wait_for_timeout(500)
        hist = page.evaluate(r"""
            () => {
              const p = document.querySelector('[data-pv-panel]');
              const rows = Array.from(p.querySelectorAll('[data-pv-row]'));
              const local = p.querySelector(
                '[data-prompt-history-revision="rev-002"]');
              const toggle = p.querySelector('[data-pv-events-toggle]');
              return {
                rows: rows.length,
                hasLocal: !!local,
                localText: local ? (local.textContent || '').replace(/\s+/g,' ').trim() : '',
                hasEventToggle: !!toggle,
              };
            }
        """)
        check(hist["hasLocal"], "local version retained in history: %r" % (hist,))
        check(hist["hasEventToggle"], "history actions toggle shown")
        if hist["hasEventToggle"]:
            page.click("[data-pv-events-toggle]")
            page.wait_for_selector("[data-pv-events]", state="visible")
            page.wait_for_timeout(300)
            evtxt = page.evaluate(
                "() => ((document.querySelector('[data-pv-events]') || {})"
                ".textContent || '').replace(/\\s+/g, ' ').trim()")
            check("переход к наследованию" in evtxt,
                  "inherit event visible in history actions: %r"
                  % (evtxt[:200],))
        _snapshot(page, shots, "inherit_history_%s" % label)

        # Restore previous local version from history.
        page.click('[data-prompt-history-revision="rev-002"]')
        page.wait_for_selector("[data-pv-detail]", state="visible")
        page.wait_for_selector("[data-pv-row-activate]", state="visible")
        page.click("[data-pv-row-activate]")
        page.wait_for_function(
            "() => ((document.querySelector('[data-pv-state]') || {})"
            ".textContent || '').indexOf('Действует собственная версия чата')"
            " >= 0", timeout=15000)
        page.wait_for_timeout(500)
        restored = page.evaluate(r"""
            () => {
              const ed = document.querySelector('[data-prompt-editor]');
              const ta = ed.querySelector('textarea');
              const btn = ed.querySelector('[data-pv-inherit-global]');
              return {
                state: ((ed.querySelector('[data-pv-state]') || {})
                  .textContent || '').trim(),
                text: ta ? ta.value : '',
                inheritBtn: !!btn,
              };
            }
        """)
        act = [x for x in log
               if str(x.get("path", "")).endswith("/activate")]
        check(len(act) == 1, "restore activation sent once: %r" % (act,))
        check(act and (act[0].get("body") or {}).get("revision_id") == LOCAL_REV,
              "restore activation targets local revision: %r" % (act,))
        check("Действует собственная версия чата" in restored["state"],
              "restored status shows local override: %r" % (restored["state"],))
        check(LOCAL_TEXT in (restored["text"] or ""),
              "restored local text in editor: %r"
              % ((restored["text"] or "")[:80],))
        check(restored["inheritBtn"], "inherit button visible again after restore")
        _snapshot(page, shots, "inherit_restored_%s" % label)

        # F-1: from inherited state create/save own version through the existing
        # editor; card status/button/text must update immediately (no reload).
        page.click("[data-pv-panel-close]")
        page.wait_for_timeout(250)
        page.click("[data-pv-inherit-global]")
        page.wait_for_function(
            "() => ((document.querySelector('[data-pv-state]') || {})"
            ".textContent || '').indexOf('Наследуется глобальная версия')"
            " >= 0", timeout=15000)
        page.wait_for_timeout(400)
        page.evaluate(r"""
            (text) => {
              const ta = document.querySelector('[data-prompt-editor] textarea');
              ta.value = text;
              ta.dispatchEvent(new Event('input', {bubbles: true}));
            }
        """, OWN_TEXT)
        page.wait_for_timeout(300)
        dirty_before_save = page.evaluate(
            "() => !!document.querySelector('[data-pv-dirty]')")
        check(dirty_before_save, "editing inherited prompt marks draft dirty")
        log.clear()
        page.click("[data-pv-save]")
        try:
            page.wait_for_function(
                "() => ((document.querySelector('[data-pv-state]') || {})"
                ".textContent || '').indexOf('Действует собственная версия чата')"
                " >= 0", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(500)
        own_save = page.evaluate(r"""
            () => {
              const ed = document.querySelector('[data-prompt-editor]');
              const ta = ed.querySelector('textarea');
              const btn = ed.querySelector('[data-pv-inherit-global]');
              return {
                state: ((ed.querySelector('[data-pv-state]') || {})
                  .textContent || '').trim(),
                inheritBtn: btn ? (btn.textContent || '')
                  .replace(/\s+/g, ' ').trim() : '',
                text: ta ? ta.value : '',
                dirty: !!document.querySelector('[data-pv-dirty]'),
                source: ((document.querySelector('[data-prompt-meta]') || {})
                  .textContent || '').replace(/\s+/g, ' ').trim(),
                hscroll: document.documentElement.scrollWidth - window.innerWidth,
              };
            }
        """)
        own_post = [x for x in log
                    if x.get("method") == "POST"
                    and str(x.get("path", "")).endswith("/api/config")]
        check(len(own_post) == 1,
              "own-version save POSTs /api/config once: %r" % (own_post,))
        check(own_post and own_post[0].get("chat") == str(CHAT_A),
              "own-version save scoped to selected chat: %r" % (own_post,))
        check(own_post and any(
            it.get("key") == KEY and it.get("value") == OWN_TEXT
            for it in (((own_post[0].get("body") or {}).get("items")) or [])),
            "own-version save sends new chat prompt text")
        check("Действует собственная версия чата" in own_save["state"],
              "immediate UI state after own-version save is chat override: %r"
              % (own_save["state"],))
        check("Наследовать глобальную версию" in own_save["inheritBtn"],
              "inherit button visible immediately after own-version save: %r"
              % (own_save["inheritBtn"],))
        check(OWN_TEXT in (own_save["text"] or ""),
              "saved own text remains in editor: %r"
              % ((own_save["text"] or "")[:80],))
        check(not own_save["dirty"],
              "dirty indicator clears after successful own-version save")
        check("Локальное переопределение" in own_save["source"],
              "editor source label updates to local override after save: %r"
              % (own_save["source"][:160],))
        check(own_save["hscroll"] <= 1,
              "no horizontal overflow after own-version save (%s): %s"
              % (label, own_save["hscroll"]))
        _snapshot(page, shots, "inherit_own_save_%s" % label)

        # Global scope: no inherit button on the same editor.
        page.evaluate("() => { const vm = window.__adminbotVm;"
                      " if (vm && vm.setActiveChat) vm.setActiveChat(null); }")
        page.wait_for_timeout(1000)
        page.goto(E.BASE + "/#/ai/prompts", wait_until="load")
        page.wait_for_timeout(700)
        global_btn = page.evaluate(
            "() => document.querySelectorAll('[data-pv-inherit-global]').length")
        check(global_btn == 0,
              "global scope/hub has no inherit button: %d" % global_btn)
        check(hscroll(page) <= 1, "no horizontal overflow at end")
        check(not errors, "no console/page errors: %r" % (errors[:5],))
    finally:
        ctx.close()
    return {"label": label, "checks": checks, "errors": errors,
            "dialogs": dialogs, "requests": log}


def hscroll(page):
    return page.evaluate(
        "() => document.documentElement.scrollWidth - window.innerWidth")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--candidate", default="")
    args = ap.parse_args()

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    E.PORT = port
    E.BASE = "http://127.0.0.1:%d" % port
    httpd = E.serve_static(port, os.path.join(REPO, "web"))

    from playwright.sync_api import sync_playwright

    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width, height, label in ((1440, 900, "desktop"),
                                     (390, 844, "mobile")):
            results.append(run_view(browser, width, height, label, args.shots))
        browser.close()
    httpd.shutdown()

    failures = [c["msg"] for r in results for c in r["checks"] if not c["ok"]]
    out = {"candidate": args.candidate, "viewport_results": results,
           "checks": sum(len(r["checks"]) for r in results),
           "failures": failures}
    if args.json:
        os.makedirs(os.path.dirname(args.json) or ".", exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2)
    print("CHECKS=%d FAILURES=%d" % (out["checks"], len(failures)))
    for f in failures:
        print("FAIL:", f)
    if failures:
        sys.exit(1)
    print("UI-PROMPT-INHERITANCE-OK")


if __name__ == "__main__":
    main()
