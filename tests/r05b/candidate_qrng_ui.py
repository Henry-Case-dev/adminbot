#!/usr/bin/env python3
"""Independent rendered QRNG UI probe on integrated candidate (loopback fixture)."""
from __future__ import annotations
import argparse
import json
import pathlib
import subprocess
import sys
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import candidate_acceptance as ca  # noqa: E402
import capture_motion as cm  # noqa: E402


class QrngFixture:
    def __init__(self, candidate: pathlib.Path, port=None):
        self.candidate = candidate
        self.port = port or cm.free_port()
        self.proc = None

    def __enter__(self):
        self.proc = subprocess.Popen(
            [sys.executable, str(HERE / "candidate_qrng_fixture.py"),
             "--port", str(self.port), "--root", str(self.candidate)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        url = "http://127.0.0.1:%d/__test/rng_state" % self.port
        for _ in range(100):
            try:
                urllib.request.urlopen(url, timeout=1).read(64)
                return self
            except Exception:
                time.sleep(0.05)
        out = self.proc.stdout.read(1500) if self.proc and self.proc.stdout else ""
        raise RuntimeError("QRNG fixture did not start: " + out)

    def __exit__(self, *a):
        if self.proc:
            self.proc.terminate()
            try: self.proc.wait(timeout=3)
            except Exception: self.proc.kill()

    def base(self):
        return "http://127.0.0.1:%d/web/" % self.port

    def post(self, path, body=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
            data=json.dumps(body or {}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())

    def state(self):
        with urllib.request.urlopen("http://127.0.0.1:%d/__test/rng_state" % self.port, timeout=10) as r:
            return json.loads(r.read().decode())

    def scenario(self, name, **kw):
        body = {"name": name}; body.update(kw)
        return self.post("/__test/rng_scenario", body)


def boot(h, fx, route, query="", wait_ms=1900, role=None):
    ctx = h.context()
    page = ctx.new_page()
    errs = h.page_errors(page, route)
    qs = ("?" + query) if query else ""
    page.goto(fx.base() + qs + route, wait_until="domcontentloaded")
    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
    page.wait_for_timeout(wait_ms)
    cm.add_measure_style(page)
    return ctx, page, errs


def open_close_details(page, selector):
    return page.evaluate("""(sel) => {
      const d=document.querySelector(sel); if(!d) return false;
      if (d.tagName === 'DETAILS') d.open = true;
      return true;
    }""", selector)


def choose_primary_ui(page, label):
    """Real visible ParticleSelect interaction for the primary source control."""
    trigger = page.locator("[data-random-controls] .nc-native-select-root .cui-ps-trigger").first
    trigger.click()
    page.wait_for_timeout(350)
    # Popup is rendered in the native select portal; choose visible option by label.
    opt = page.locator(".nc-native-select-root .cui-ps-option").filter(has_text=label).first
    try:
        opt.click(timeout=2500)
    except Exception:
        # popup may be open but click intercepted; use keyboard selection on native
        page.keyboard.press("Escape")
        raise
    page.wait_for_timeout(450)
    ival = page.evaluate("() => document.querySelector('#random-primary-select').value")
    return {"native_value": ival}


def run_qrng_ui(h, candidate, out):
    res = {"scenario": "QRNG_rendered_ui_Q1_Q10_Q11_and_status", "candidate_head": cm.git_rev(candidate),
           "at": cm.now_iso(), "checks": {}}
    with QrngFixture(candidate) as fx:
        # ── Q1 server-confirmed auto chain rendered on Modules→Random ──────
        fx.scenario("Q1_auto")
        ctx, page, errs = boot(h, fx, "#/modules/random")
        q1 = page.evaluate("""() => {
          const t=sel=>{const e=document.querySelector(sel);return e?(e.innerText||e.textContent||'').replace(/\\s+/g,' ').trim():'';};
          const rows=[...document.querySelectorAll('[data-random-provider-summary]')].map(e=>({
            id:e.getAttribute('data-random-provider-summary'),
            text:(e.innerText||'').replace(/\\s+/g,' ').trim()}));
          return {
            summaryLines:[...document.querySelectorAll('[data-random-summary-line]')].map(e=>e.innerText.trim()),
            forecast:t('[data-random-forecast]'),
            chain:t('[data-random-chain-actual]'),
            fallbackState:t('[data-random-fallback-state]'),
            fallbackNote:t('[data-random-fallback-note]'),
            rows,
            primarySelect:document.querySelector('#random-primary-select')?.value,
            effective:t('[data-random-summary-effective]'),
            reason:t('[data-random-now-reason]'),
            body:(document.body.innerText||''),
          };
        }""")
        open_close_details(page, "[data-random-provider-details]")
        page.wait_for_timeout(200)
        q1_diag = page.evaluate("""() => {
          const d=document.querySelector('[data-random-ibm-diagnosis]');
          const card=document.querySelector('[data-random-ibm-card]');
          return {diag: d?(d.innerText||'').replace(/\\s+/g,' ').trim():'',
                  card: card?(card.innerText||'').replace(/\\s+/g,' ').trim().slice(0,500):''};
        }""")
        page.screenshot(path=str(out / "qrng_q1_modules.png"))
        q1_ok = bool(
            "Резерв: ANU Quantum Numbers → LfDR QRNG (автоматически)" in q1["summaryLines"][0] and
            "ANU Quantum Numbers" in q1["summaryLines"][1] and
            "запас выбранного источника пуст" in q1["summaryLines"][1] and
            "ANU Quantum Numbers" in q1["forecast"] and "IBM Quantum" in q1["forecast"] and
            "IBM Quantum → ANU Quantum Numbers → LfDR QRNG" in q1["chain"] and
            q1["primarySelect"] == "ibm_quantum" and
            "автоматический порядок" in q1["fallbackState"] and
            any(r["id"] == "ibm_quantum" and "запас: 0" in r["text"] for r in q1["rows"]) and
            any(r["id"] == "anu" and "запас: 2" in r["text"] for r in q1["rows"]) and
            any(r["id"] == "lfdr" and "запас: 3" in r["text"] for r in q1["rows"]) and
            "2076/2048" not in q1["body"] and "из лимита источника" in q1["rows"][0]["text"] and
            "нет доступа к экземпляру" in q1_diag["diag"] and
            "Проверьте, что учётная запись ключа имеет доступ" in q1_diag["diag"])
        res["checks"]["Q1_auto_chain_ui"] = {"ok": q1_ok, "data": q1, "ibm_diag": q1_diag,
                                             "errors": errs[:5]}
        ctx.close()

        # ── Q10 primary preview/cancel/save/error + fallback draft/save ────
        fx.scenario("Q1_auto")
        ctx, page, errs = boot(h, fx, "#/modules/random")
        q10 = {"errors": errs[:5]}
        # initial select visible interaction
        def ui_state():
            return page.evaluate("""() => {
              const t=sel=>{const e=document.querySelector(sel);return e?(e.innerText||e.textContent||'').replace(/\\s+/g,' ').trim():'';};
              return {primaryNative:document.querySelector('#random-primary-select')?.value,
                draftBar:!!document.querySelector('[data-primary-draft-bar]'),
                preview:t('[data-primary-preview]'), previewNote:t('[data-primary-preview-note]'),
                summary:t('[data-random-summary-line="1"]'),
                chain:t('[data-random-chain-actual]'),
                fallbackRows:[...document.querySelectorAll('[data-random-fallback]')].map(e=>({
                  id:e.getAttribute('data-random-fallback'),
                  enabled: !!e.querySelector('[data-random-fallback-include]')?.checked,
                  status:(e.querySelector('[data-random-fallback-status]')||{}).innerText||'',
                  text:(e.innerText||'').replace(/\\s+/g,' ').trim()})),
                fbState:t('[data-random-fallback-state]'),
                warn:t('[data-random-fallback-empty-warning]'),
                chainPreview:t('[data-random-chain-preview]'),
                fallbackDraftBar:!!document.querySelector('[data-random-fallback-draft-bar]'),
                fallbackOn: !!document.querySelector('[data-random-fallback-toggle]')?.checked,
                fallbackSwitch:t('[data-random-fallback-switch-state]'),
                fallbackNote:t('[data-random-fallback-note]'),
              };
            }""")
        # Preview before save
        try:
            choose_primary_ui(page, "ANU Quantum Numbers")
            pick_err = None
        except Exception as e:
            pick_err = cm.sanitize(str(e), 220)
        page.wait_for_timeout(250)
        st_preview = ui_state()
        reqs_preview = fx.state()["scn_requests"]
        q10["primary_preview"] = {"state": st_preview, "requests": reqs_preview, "pick_error": pick_err,
            "ok": bool(st_preview["draftBar"] and "Будет: ANU Quantum Numbers → LfDR QRNG" in st_preview["preview"]
                       and len(reqs_preview) == 0)}
        # Cancel
        page.click("[data-primary-draft-cancel]"); page.wait_for_timeout(250)
        st_cancel = ui_state()
        q10["primary_cancel"] = {"state": st_cancel, "requests": fx.state()["scn_requests"],
            "ok": bool(not st_cancel["draftBar"] and st_cancel["primaryNative"] == "ibm_quantum"
                       and len(fx.state()["scn_requests"]) == 0)}
        # Select again and save
        choose_primary_ui(page, "ANU Quantum Numbers")
        page.wait_for_timeout(200)
        page.click("[data-primary-draft-save]")
        page.wait_for_timeout(900)
        st_save = ui_state()
        reqs_save = fx.state()["scn_requests"]
        payloads = [r["body"] for r in reqs_save]
        q10["primary_save"] = {"state": st_save, "requests": reqs_save,
            "ok": bool(len(reqs_save) == 1 and
                       [i["key"] for i in payloads[0].get("items", [])] == ["random.primary_provider"] and
                       payloads[0]["items"][0]["value"] == "anu" and
                       not any(k.startswith("keys.") for i in payloads[0].get("items", []) for k in [i["key"]]) and
                       not st_save["draftBar"] and st_save["primaryNative"] == "anu" and
                       "ANU Quantum Numbers" in st_save["summary"] and
                       "ANU Quantum Numbers → LfDR QRNG" in st_save["chain"])}
        # Reload page -> confirmed server chain persists
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=20000)
        page.wait_for_timeout(1700)
        st_reload = ui_state()
        q10["persist_after_reload"] = {"state": st_reload,
            "ok": bool(st_reload["primaryNative"] == "anu" and
                       "ANU Quantum Numbers → LfDR QRNG" in st_reload["chain"])}
        # Save error retains draft, writes nothing
        fx.scenario("Q1_auto")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=20000)
        page.wait_for_timeout(1600)
        fx.scenario("Q1_auto", no_reset=True, fail_next_save=True)
        try:
            choose_primary_ui(page, "LfDR QRNG")
            page.wait_for_timeout(200)
            page.click("[data-primary-draft-save]")
            page.wait_for_timeout(700)
        except Exception as e:
            q10["error_pick"] = cm.sanitize(str(e), 220)
        st_err = ui_state()
        reqs_err = fx.state()["scn_requests"]
        q10["primary_save_error"] = {"state": st_err, "requests": reqs_err,
            "ok": bool(len(reqs_err) == 1 and st_err["draftBar"] and
                       st_err["primaryNative"] == "lfdr" and
                       "IBM Quantum" in st_err["chain"] and
                       fx.state()["config"]["random.primary_provider"]["value"] == "")}
        # cancel draft
        if st_err["draftBar"]:
            page.click("[data-primary-draft-cancel]"); page.wait_for_timeout(200)
        st_err_cancel = ui_state()
        q10["primary_after_error_cancel"] = {"state": st_err_cancel,
            "ok": bool(not st_err_cancel["draftBar"] and
                       st_err_cancel["primaryNative"] == "ibm_quantum")}
        # Fallback manual edit: uncheck all -> warning/preview -> cancel -> save -> reload
        fx.scenario("Q10_manual")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=20000)
        page.wait_for_timeout(1700)
        pre_fb = ui_state()
        # uncheck both manual options
        for pid in ("lfdr", "anu"):
            cb = page.locator('[data-random-fallback="%s"] [data-random-fallback-include]' % pid)
            if cb.count() and cb.is_checked():
                cb.uncheck()
                page.wait_for_timeout(120)
        st_fb_draft = ui_state()
        q10["fallback_clear_draft"] = {"pre": pre_fb, "draft": st_fb_draft,
            "ok": bool(st_fb_draft["fallbackDraftBar"] and st_fb_draft["warn"] and
                       "вернётся автоматический порядок" in st_fb_draft["warn"] and
                       "Итоговая цепочка после сохранения" in st_fb_draft["chainPreview"] and
                       all(not r["enabled"] for r in st_fb_draft["fallbackRows"] if r["id"] in ("anu", "lfdr")))}
        page.click("[data-random-fallback-cancel]"); page.wait_for_timeout(250)
        st_fb_cancel = ui_state()
        q10["fallback_cancel"] = {"state": st_fb_cancel, "requests": fx.state()["scn_requests"],
            "ok": bool(not st_fb_cancel["fallbackDraftBar"] and
                       [r["id"] for r in st_fb_cancel["fallbackRows"] if r["enabled"]] == ["lfdr", "anu"] and
                       len(fx.state()["scn_requests"]) == 0)}
        for pid in ("lfdr", "anu"):
            cb = page.locator('[data-random-fallback="%s"] [data-random-fallback-include]' % pid)
            if cb.count() and cb.is_checked():
                cb.uncheck(); page.wait_for_timeout(100)
        page.click("[data-random-fallback-save]"); page.wait_for_timeout(900)
        st_fb_save = ui_state()
        reqs_fb = fx.state()["scn_requests"]
        fb_payload = reqs_fb[-1]["body"] if reqs_fb else {}
        q10["fallback_save_auto"] = {"state": st_fb_save, "requests": reqs_fb,
            "ok": bool(len(reqs_fb) == 1 and
                       [i["key"] for i in fb_payload.get("items", [])] == ["random.fallback_order"] and
                       fb_payload["items"][0]["value"] == [] and
                       not st_fb_save["fallbackDraftBar"] and
                       "автоматический порядок" in st_fb_save["fbState"] and
                       "автоматически" in st_fb_save["summary"] and
                       "IBM Quantum → ANU Quantum Numbers → LfDR QRNG" in st_fb_save["chain"])}
        # Toggle fallback off -> explicit only primary, raw order preserved server-side
        fx.scenario("Q10_manual")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=20000)
        page.wait_for_timeout(1600)
        toggle = page.locator("[data-random-fallback-toggle]")
        toggle.evaluate("(el)=>{ el.click(); }")
        page.wait_for_timeout(900)
        st_off = ui_state()
        reqs_off = fx.state()["scn_requests"]
        q10["fallback_off_toggle"] = {"state": st_off, "requests": reqs_off,
            "config": fx.state()["config"]["random.fallback_enabled"],
            "ok": bool(not st_off["fallbackOn"] and "выключено" in st_off["fallbackSwitch"] and
                       "резерв отключён" in st_off["fallbackNote"].lower())}
        # Reload preserve OFF
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=20000)
        page.wait_for_timeout(1400)
        st_off2 = ui_state()
        q10["fallback_off_reload"] = {"state": st_off2,
            "ok": bool(not st_off2["fallbackOn"] and "выключено" in st_off2["fallbackSwitch"])}
        # Permissions: limited role cannot edit
        fx.scenario("Q1_auto")
        ctx_lim, page_lim, errs_lim = boot(h, fx, "#/modules/random", query="fixture_role=limited")
        perm = page_lim.evaluate("""() => {
          const sel=document.querySelector('#random-primary-select');
          const tog=document.querySelector('[data-random-fallback-toggle]');
          const cbs=[...document.querySelectorAll('[data-random-fallback-include]')];
          return {hash:location.hash, controlsPresent:!!document.querySelector('[data-random-controls]'),
            primaryDisabled: sel ? !!sel.disabled : null,
            toggleDisabled: tog ? !!tog.disabled : null,
            checkboxesDisabled: cbs.length ? cbs.every(e=>e.disabled) : null,
            checkboxCount: cbs.length,
            globalOnly: (document.querySelector('[data-random-global-only]')?.innerText||'').trim(),
            saveButtons: document.querySelectorAll('[data-random-fallback-save],[data-primary-draft-save]').length,
            head:(document.querySelector('h1,h2,.nc-frame__title')?.innerText||'').trim()};
        }""")
        q10["limited_role"] = {"state": perm, "errors": errs_lim[:5],
            "ok": bool((not perm["controlsPresent"]) or
                       (perm["primaryDisabled"] and perm["toggleDisabled"] and
                        perm["saveButtons"] == 0 and perm["globalOnly"]))}
        ctx_lim.close()
        ctx.close()
        res["checks"]["Q10_primary_fallback_ui"] = {"ok": all(
            v.get("ok", False) for k, v in q10.items() if isinstance(v, dict)), "sections": q10}

        # ── Q11 Status summary/source/next-due + IBM success display ───────
        fx.scenario("Q11_scheduled")
        ctx, page, errs = boot(h, fx, "#/")
        st_sched = page.evaluate("""() => {
          const t=sel=>{const e=document.querySelector(sel);return e?(e.innerText||e.textContent||'').replace(/\\s+/g,' ').trim():'';};
          const mechs=[...document.querySelectorAll('[data-quantum-mechanism]')].map(e=>({
            id:e.getAttribute('data-quantum-mechanism'),
            nextState:e.querySelector('[data-quantum-next-state]')?.getAttribute('data-quantum-next-state'),
            text:(e.innerText||'').replace(/\\s+/g,' ').trim()}));
          return {badge:t('[data-random-source] .badge'),
                  headerText:t('[data-random-source]'),
                  sourceBadgeText:t('[data-random-source]'),
                  randomBlock:t('[data-random-source]'),
                  details:document.querySelector('[data-random-details]')?.open||false,
                  mechs,
                  quantumBlock:t('[data-quantum-ritm]'),
                  body:(document.body.innerText||'')};
        }""")
        open_close_details(page, "[data-random-details]")
        page.wait_for_timeout(200)
        st_details = page.evaluate("""() => {
          const t=sel=>{const e=document.querySelector(sel);return e?(e.innerText||e.textContent||'').replace(/\\s+/g,' ').trim():'';};
          const blk=document.querySelector('[data-random-status-provider-reserves]');
          const br=blk?blk.getBoundingClientRect():null;
          return {reserveBreakdown:t('[data-random-status-reserve-breakdown]'),
                  providerReserves:t('[data-random-status-provider-reserves]'),
                  providerReserveRows:[...document.querySelectorAll('[data-random-status-provider-reserves] span')].map(e=>({
                    text:(e.innerText||e.textContent||'').replace(/\\s+/g,' ').trim(),
                    rect:(()=>{const r=e.getBoundingClientRect();return [r.left,r.top,r.width,r.height];})()})),
                  providerBlockPresent:!!blk,
                  providerBlockVisible:!!(blk && br && br.width>0 && br.height>0 &&
                    getComputedStyle(blk).display!=='none' && getComputedStyle(blk).visibility!=='hidden'),
                  lastUse:t('[data-random-last-use]'),
                  ibmDiag:t('[data-random-status-ibm-diagnosis]')};
        }""")
        page.screenshot(path=str(out / "qrng_q11_scheduled_status.png"), full_page=False)
        # Scroll the real Status technical-details provider block into view and
        # capture the rendered values (visual proof of the split-reserve UI).
        try:
            page.locator('[data-random-status-provider-reserves]').scroll_into_view_if_needed()
            page.wait_for_timeout(150)
        except Exception:
            pass
        prov_visual = page.evaluate("""() => {
          const blk=document.querySelector('[data-random-status-provider-reserves]');
          if(!blk) return {present:false};
          const r=blk.getBoundingClientRect();
          const vp={w:window.innerWidth,h:window.innerHeight};
          const rows=[...blk.querySelectorAll('span')].map(e=>{
            const er=e.getBoundingClientRect();
            return {text:(e.innerText||'').replace(/\\s+/g,' ').trim(),
                    visible:er.width>0&&er.height>0&&er.top>=0&&er.left>=0&&er.bottom<=vp.h&&er.right<=vp.w};
          });
          return {present:true, rect:[r.left,r.top,r.width,r.height],
                  blockInViewport:r.top>=0&&r.bottom<=vp.h&&r.width>0&&r.height>0,
                  rows, viewport:vp};
        }""")
        try:
            page.locator('[data-random-status-provider-reserves]').screenshot(path=str(out / "qrng_status_provider_reserves.png"))
        except Exception:
            pass
        q11_ok = bool(
            "квантовый" in st_sched["badge"] and
            "фактически: ANU Quantum Numbers" in st_sched["randomBlock"] and
            "запас всего: 5" in st_sched["randomBlock"] and
            "по цепочке: 5" in st_sched["randomBlock"] and
            len(st_sched["mechs"]) == 2 and
            all(m["nextState"] == "scheduled" for m in st_sched["mechs"]) and
            all("следующая:" in m["text"] and "(через " in m["text"] and "через 0 с" not in m["text"] for m in st_sched["mechs"]) and
            all("квантовый · ANU Quantum Numbers" in m["text"] for m in st_sched["mechs"]) and
            "по действующей цепочке: 5" in st_details["reserveBreakdown"] and
            "ANU Quantum Numbers" in st_details["lastUse"] and
            "нет доступа к экземпляру" in st_details["ibmDiag"])
        res["checks"]["Q11_scheduled_status_ui"] = {"ok": q11_ok, "data": st_sched,
            "details": st_details, "errors": errs[:5]}
        # Separate server-contract sync check: Status technical details must show
        # per-provider reserves (addendum §3.3 item 4).
        expected_provider_rows = ["IBM Quantum: 0", "ANU Quantum Numbers: 2", "LfDR QRNG: 3"]
        status_row_texts = [r["text"] for r in st_details["providerReserveRows"]]
        status_reserves_ok = bool(
            st_details["providerBlockPresent"] and st_details["providerBlockVisible"] and
            len(status_row_texts) == 3 and
            all(x in status_row_texts for x in expected_provider_rows))
        visual_rows = [r["text"] for r in prov_visual.get("rows", [])]
        visual_ok = bool(prov_visual.get("present") and prov_visual.get("blockInViewport") and
                         len(visual_rows) == 3 and all(x in visual_rows for x in expected_provider_rows) and
                         all(r.get("visible") for r in prov_visual.get("rows", [])))
        res["checks"]["Status_per_provider_reserves_ui"] = {
            "ok": bool(status_reserves_ok and visual_ok),
            "route": "#/",
            "selector": "[data-random-status-provider-reserves]",
            "observed": st_details["providerReserves"],
            "observed_rows": st_details["providerReserveRows"],
            "expected_contains": expected_provider_rows,
            "provider_block_visible": st_details["providerBlockVisible"],
            "visual": prov_visual,
            "screenshot": "qrng_status_provider_reserves.png",
            "note": "Status renders canonical randomSource.providers from server rows.",
        }
        ctx.close()
        # Same scenario on Modules→Random and Status technical details must agree.
        ctx, page, errs_m = boot(h, fx, "#/modules/random")
        mod_provider_state = page.evaluate("""() => {
          const rows=[...document.querySelectorAll('[data-random-provider-summary]')].map(e=>({
            id:e.getAttribute('data-random-provider-summary'),
            text:(e.innerText||e.textContent||'').replace(/\\s+/g,' ').trim()}));
          return {rows, body:(document.body.innerText||'')};
        }""")
        ctx.close()
        mod_by_id = {r["id"]: r["text"] for r in mod_provider_state["rows"]}
        mod_expected = [("ibm_quantum", "запас: 0"), ("anu", "запас: 2"), ("lfdr", "запас: 3")]
        mod_ok = bool(len(mod_provider_state["rows"]) == 3 and all(
            pid in mod_by_id and frag in mod_by_id[pid] for pid, frag in mod_expected))
        labels = {"IBM Quantum": "ibm_quantum", "ANU Quantum Numbers": "anu", "LfDR QRNG": "lfdr"}
        status_by_id = {}
        for row in st_details["providerReserveRows"]:
            txt = row["text"]
            if ": " not in txt:
                continue
            label, val = txt.rsplit(": ", 1)
            pid = labels.get(label.strip())
            if pid and val.strip().isdigit():
                status_by_id[pid] = int(val.strip())
        mod_reserves = {}
        import re as _re
        for pid, txt in mod_by_id.items():
            m = _re.search(r"запас:\s*(\d+)", txt)
            if m:
                mod_reserves[pid] = int(m.group(1))
        expected_map = {"ibm_quantum": 0, "anu": 2, "lfdr": 3}
        totals_ok = bool("Запас всего: 5" in st_details["reserveBreakdown"] and
                         "по действующей цепочке: 5" in st_details["reserveBreakdown"] and
                         sum(status_by_id.values()) == 5 and sum(mod_reserves.values()) == 5)
        res["checks"]["Providers_modules_status_consistency"] = {
            "ok": bool(status_reserves_ok and mod_ok and totals_ok and
                       status_by_id == expected_map and mod_reserves == expected_map),
            "status_rows": st_details["providerReserveRows"],
            "status_map": status_by_id,
            "modules_rows": mod_provider_state["rows"],
            "modules_map": mod_reserves,
            "reserve_breakdown": st_details["reserveBreakdown"],
            "expected_map": expected_map,
            "errors": errs_m[:5],
        }
        # Click "Проверить IBM" on Modules→Random -> server-confirmed success
        # clears current failure label; no QPU/refill claim.
        fx.scenario("Q1_auto")
        ctx, page, errs = boot(h, fx, "#/modules/random")
        page.click("[data-random-action-check-ibm]")
        page.wait_for_timeout(900)
        open_close_details(page, "[data-random-provider-details]")
        page.wait_for_timeout(200)
        after_check = page.evaluate("""() => {
          const t=sel=>{const e=document.querySelector(sel);return e?(e.innerText||e.textContent||'').replace(/\\s+/g,' ').trim():'';};
          return {diag:t('[data-random-ibm-diagnosis]'),
                  card:t('[data-random-ibm-card]'),
                  body:(document.body.innerText||'')};
        }""")
        res["checks"]["IBM_access_button_ui"] = {"ok": bool(
            after_check["diag"].startswith("Доступ подтверждён, текущих проблем нет") and
            "Причина:" not in after_check["diag"] and
            "Проверьте, что учётная запись ключа имеет доступ" not in after_check["diag"] and
            any("/api/random/test" in str(r.get("path")) for r in fx.state()["requests"][-5:])),
            "state": after_check, "requests": fx.state()["requests"][-3:],
            "errors": errs[:5]}
        ctx.close()
        # Overdue / disabled states
        fx.scenario("Q11_overdue")
        ctx, page, errs = boot(h, fx, "#/")
        st_over = page.evaluate("""() => {
          const mechs=[...document.querySelectorAll('[data-quantum-mechanism]')].map(e=>({
            id:e.getAttribute('data-quantum-mechanism'),
            nextState:e.querySelector('[data-quantum-next-state]')?.getAttribute('data-quantum-next-state'),
            text:(e.innerText||'').replace(/\\s+/g,' ').trim()}));
          return {mechs, body:(document.body.innerText||'')};
        }""")
        page.screenshot(path=str(out / "qrng_q11_overdue_status.png"), full_page=False)
        by = {m["id"]: m for m in st_over["mechs"]}
        q11_over_ok = bool(
            by.get("nostalgia", {}).get("nextState") == "overdue" and
            "проверка просрочена" in by.get("nostalgia", {}).get("text", "") and
            "назад" in by.get("nostalgia", {}).get("text", "") and
            "через 0 с" not in st_over["body"] and
            by.get("initiative", {}).get("nextState") == "disabled" and
            "расписание отключено" in by.get("initiative", {}).get("text", ""))
        res["checks"]["Q11_overdue_disabled_ui"] = {"ok": q11_over_ok, "data": st_over,
                                                    "errors": errs[:5]}
        ctx.close()
        # Q9 split status render on Status page (total vs reachable)
        fx.scenario("Q9_split")
        ctx, page, errs = boot(h, fx, "#/")
        q9 = page.evaluate("""() => {
          const t=sel=>{const e=document.querySelector(sel);return e?(e.innerText||e.textContent||'').replace(/\\s+/g,' ').trim():'';};
          return {block:t('[data-random-source]'), body:(document.body.innerText||'')};
        }""")
        res["checks"]["Q9_status_split_ui"] = {"ok": bool(
            "запас всего: 1510" in q9["block"] and "по цепочке: 10" in q9["block"] and
            "1510/2048" not in q9["body"]), "data": q9, "errors": errs[:5]}
        ctx.close()
    res["ok"] = all(v.get("ok") for v in res["checks"].values())
    cm.write_json(out / "qrng_ui.json", res)
    return res
