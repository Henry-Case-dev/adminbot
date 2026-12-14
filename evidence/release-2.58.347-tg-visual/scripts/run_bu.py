"""Browser Use (local Chrome, CDP) checks for the moderation cards.

Execute inside `browser_exec`; helpers new_tab/goto_url/wait_for_load/js/cdp/
capture_screenshot are provided by the Browser Use server.  The script writes
only evidence under evidence/release-2.58.347-tg-visual/bu/.
"""
import json
import os
import re

base = "http://127.0.0.1:47831"
ev = "/workspace/adminbot/evidence/release-2.58.347-tg-visual"
bu = os.path.join(ev, "bu")
os.makedirs(bu, exist_ok=True)
cards = json.load(open(os.path.join(ev, "cards.json"), encoding="utf-8"))
# The shared Browser Use session may have no current tab after another task.
new_tab("about:blank")
wait_for_load()
FORBIDDEN = [
    "fingerprint", "capability", "target_user_id", "target_username",
    "target_label", "media_restrict", "media_allow", "until_date",
    "stars_paid", "refund_pending", "callback_data", "session_id",
    "order_id", "vote_id", "payload", "shopmod:", "sp:ic", "sp:ie",
    "sp:ix", "sp:st", "sp:mine", "sp:close", "NULL", "None",
]
HEX = re.compile(
    r"\b[0-9a-f]{16,}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-"
    r"[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
USER = re.compile(r"\(\#\d+\)")


def norm(value):
    return str(value or "").replace("⭐", "★")


DOM_JS = r"""
(() => {
  const vw = innerWidth;
  const doc = document.documentElement;
  const rectOf = (el) => { const r = el.getBoundingClientRect(); return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width,height:r.height}; };
  const rgba = (value) => { const m = String(value||'').match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(',').map(parseFloat); return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1}; };
  const lum = (c) => { const f=(v)=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)}; return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b); };
  const bgOf = (el) => { let n=el; while(n){ const c=rgba(getComputedStyle(n).backgroundColor); if(c&&c.a>0.99) return c; n=n.parentElement;} return {r:14,g:22,b:33,a:1}; };
  const contrast = (a,b) => { const l1=lum(a),l2=lum(b); return (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05); };
  const visible = (el) => { const s=getComputedStyle(el), r=el.getBoundingClientRect(); return s.display!=='none'&&s.visibility!=='hidden'&&parseFloat(s.opacity||'1')>0&&r.width>0&&r.height>0; };
  const textOf = (el) => (el.innerText||'').trim();
  const bubbles = [...document.querySelectorAll('.bubble,.poll')].map((el)=>{ const r=rectOf(el), cs=getComputedStyle(el); return {cls:el.className,...r,visible:visible(el),overflow:el.scrollWidth>el.clientWidth+1,fontSize:parseFloat(cs.fontSize)}; });
  const buttons = [...document.querySelectorAll('button')].map((el)=>{ const r=rectOf(el), cs=getComputedStyle(el); return {tag:el.tagName,type:el.getAttribute('type'),text:textOf(el),action:el.getAttribute('data-action'),callback:el.getAttribute('data-callback'),poll_option:el.getAttribute('data-poll-option'),disabled:!!el.disabled,...r,visible:visible(el),clipped:el.scrollWidth>el.clientWidth+1||el.scrollHeight>el.clientHeight+1,fontSize:parseFloat(cs.fontSize),contrast:Number(contrast(rgba(cs.color),bgOf(el)).toFixed(2))}; });
  const overflowNodes = [...document.querySelectorAll('body *')].filter((el)=>visible(el)&&!['SCRIPT','STYLE'].includes(el.tagName)).map((el)=>({el,r:rectOf(el)})).filter(({r})=>r.right>vw+0.5||r.left<-0.5).map(({el,r})=>({tag:el.tagName,cls:String(el.className||''),text:textOf(el).slice(0,60),...r}));
  const example = document.querySelector('.bubble-body,.poll-question,button');
  const textColor = rgba(example?getComputedStyle(example).color:'#e9eef5');
  const textBg = example?bgOf(example):{r:24,g:37,b:51,a:1};
  return {vw,docScrollWidth:doc.scrollWidth,clientWidth:doc.clientWidth,bodyScrollWidth:document.body.scrollWidth,overflow:doc.scrollWidth>doc.clientWidth,bodyOverflow:document.body.scrollWidth>doc.clientWidth,bubbles,buttons,overflowNodes,contrast:Number(contrast(textColor,textBg).toFixed(2)),visibleText:document.body.innerText,buttonText:buttons.map((b)=>b.text),bodyData:{card:document.body.getAttribute('data-card'),candidate:document.body.getAttribute('data-candidate'),version:document.body.getAttribute('data-version')}};
})()
"""

p2_poll_seconds = int(cards["independent_expectations"]["p2_poll_seconds"])
if p2_poll_seconds % 60 == 0:
    p2_poll_footer = f"Открытое голосование, {p2_poll_seconds // 60} мин"
else:
    p2_poll_footer = f"Открытое голосование, {p2_poll_seconds} сек"
summary = {
    "engine": "Browser Use local Chrome (CDP)",
    "browser": None,
    "device_scale_factor": 2,
    "candidate": cards["candidate"],
    "version": cards["version"],
    "base_url": base,
    "checks": [],
    "screenshots": [],
    "failures": [],
}
summary["browser"] = {
    "userAgent": js("navigator.userAgent"),
    "version": cdp("Browser.getVersion"),
}
for card in cards["cards"]:
    url = base + "/" + card["id"] + ".html"
    tab = new_tab(url)
    wait_for_load()
    expected_labels = []
    expected_actions = []
    for msg in card["messages"]:
        if msg["kind"] == "poll":
            for i, label in enumerate(msg["options"]):
                expected_labels.append(label)
                expected_actions.append("poll-%d" % i)
        for btn in msg.get("buttons", []):
            expected_labels.append(btn["text"])
            expected_actions.append(btn.get("action"))
    for width in (360, 1024):
        goto_url(url)
        wait_for_load()
        cdp("Emulation.setDeviceMetricsOverride", width=width, height=900,
            deviceScaleFactor=2, mobile=False)
        js("window.scrollTo(0,0)")
        js("new Promise(r => setTimeout(r, 120))")
        dom = js(DOM_JS)
        visible = norm(dom["visibleText"])
        forbidden_hits = [
            token for token in FORBIDDEN
            if re.search(r"(?<![\w])" + re.escape(token) + r"(?![\w])",
                         visible, re.I)]
        if "{" in visible or "}" in visible:
            forbidden_hits.append("json-brace")
        hex_hits = HEX.findall(visible)
        user_hits = USER.findall(visible)
        missing = [want for want in card.get("expected_contains", [])
                   if norm(want) not in visible]
        actual_labels = [norm(x) for x in dom["buttonText"]]
        expected_norm = [norm(x) for x in expected_labels]
        checks = {
            "viewport": dom["vw"] == width,
            "candidate_version_match": dom["bodyData"] == {
                "card": card["id"],
                "candidate": cards["candidate"],
                "version": cards["version"]},
            "poll_timer_p2_fact": (
                True if card["id"] != "confirm"
                else p2_poll_footer in visible
                and "10 мин" not in visible),
            "no_document_overflow": not dom["overflow"],
            "no_body_overflow": not dom["bodyOverflow"],
            "no_overflow_nodes": len(dom["overflowNodes"]) == 0,
            "bubbles_visible": all(b["visible"] for b in dom["bubbles"]),
            "bubbles_no_internal_overflow": all(
                not b["overflow"] for b in dom["bubbles"]),
            "buttons_are_real": all(
                b["tag"] == "BUTTON" and b["type"] == "button"
                and not b["disabled"] and b["visible"]
                for b in dom["buttons"]),
            "buttons_not_clipped": all(
                not b["clipped"] for b in dom["buttons"]),
            "buttons_match_expected": actual_labels == expected_norm,
            "button_actions_match": (
                [b["action"] for b in dom["buttons"]] == expected_actions),
            "no_internal_tokens": not forbidden_hits,
            "no_service_hex_ids": not hex_hits,
            "expected_text_present": not missing,
            "text_contrast>=4.5": dom["contrast"] >= 4.5,
            "button_contrast>=4.5": all(
                b["contrast"] >= 4.5 for b in dom["buttons"]),
            "font_size>=14": all(b["fontSize"] >= 14 for b in dom["bubbles"])
            and all(b["fontSize"] >= 14 for b in dom["buttons"]),
        }
        shot = os.path.join(bu, "%s-%s.png" % (card["id"], width))
        capture_screenshot(shot)
        js("window.__clicks=[]")
        js("document.querySelectorAll('button[data-action]')"
           ".forEach(b=>b.click())")
        clicks = js("window.__clicks")
        checks["clicks_delivered"] = (
            [c["action"] for c in clicks] == expected_actions)
        checks["click_labels_match"] = (
            [norm(c["label"]) for c in clicks] == actual_labels)
        result = {
            "card": card["id"], "width": width, "device_scale_factor": 2,
            "poll_seconds_expected": (
                p2_poll_seconds if card["id"] == "confirm" else None),
            "checks": checks, "screenshot": shot.replace(
                "/workspace/adminbot/", ""),
            "dom": {
                "vw": dom["vw"],
                "docScrollWidth": dom["docScrollWidth"],
                "clientWidth": dom["clientWidth"],
                "bodyScrollWidth": dom["bodyScrollWidth"],
                "overflowNodes": dom["overflowNodes"],
                "bubbles": dom["bubbles"],
                "buttons": dom["buttons"],
                "contrast": dom["contrast"],
                "visibleText": visible,
                "forbidden_hits": forbidden_hits,
                "service_hex_ids": hex_hits,
                "telegram_user_id_labels": user_hits,
                "missing_expected_text": missing,
                "clicks": clicks,
                "bodyData": dom["bodyData"],
            },
            "failures": [key for key, ok in checks.items() if not ok],
        }
        with open(os.path.join(bu, "%s-%s.json" % (card["id"], width)),
                  "w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        summary["checks"].append({
            "card": card["id"], "width": width,
            "pass": not result["failures"],
            "failures": result["failures"],
            "screenshot": result["screenshot"],
        })
        summary["screenshots"].append(result["screenshot"])
        if result["failures"]:
            summary["failures"].append({
                "card": card["id"], "width": width,
                "failures": result["failures"]})
summary["counts"] = {
    "cards": len(cards["cards"]), "widths": 2,
    "checks": len(summary["checks"]),
    "passed": sum(1 for check in summary["checks"] if check["pass"]),
    "failed": len(summary["failures"]),
    "screenshots": len(summary["screenshots"]),
}
summary["verdict"] = "PASS" if not summary["failures"] else "FAIL"
with open(os.path.join(ev, "bu", "checks.json"), "w",
          encoding="utf-8") as handle:
    json.dump(summary, handle, ensure_ascii=False, indent=2)
    handle.write("\n")
print(json.dumps({"verdict": summary["verdict"],
                  "counts": summary["counts"],
                  "browser": summary["browser"]}, ensure_ascii=False))
