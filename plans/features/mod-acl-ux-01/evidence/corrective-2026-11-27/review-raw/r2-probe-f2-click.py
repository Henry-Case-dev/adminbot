import json, os, socket, sys
ROOT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mod-acl-corrective-642636ad5987-b5ae3e38"
sys.path.insert(0, ROOT); os.chdir(ROOT)
import tools.ui_mod_acl_m4_catalog_e2e as e2e
from playwright.sync_api import sync_playwright
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
e2e.PORT = port
httpd = e2e._start_server()
posts = []
def handler(route, request):
    path = request.url.split("?")[0]
    if request.method == "POST":
        posts.append({"path": path, "body": (request.post_data or "")[:400], "chat": request.headers.get("x-chat-id")})
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "saved": True}))
    if path.endswith("/api/config"):
        chat = bool(request.headers.get("x-chat-id"))
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(e2e.CONFIG_CHAT if chat else e2e.CONFIG_GLOBAL))
    return route.fulfill(status=200, content_type="application/json", body=json.dumps(e2e._stub_for(request.url)))
with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width":390,"height":844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx.add_init_script(e2e.TMA_STUB); ctx.route("**/api/**", handler)
    page = ctx.new_page()
    page.goto("http://127.0.0.1:%d/web/index.html#/modules" % port, wait_until="load")
    page.wait_for_selector('article[data-mod="mod_experience"]', timeout=20000)
    page.wait_for_timeout(900)
    geo = page.evaluate("""() => {
      const card=document.querySelector('article[data-mod="mod_experience"]');
      card.querySelector('[data-module-chat-tristate="on"]').scrollIntoView({block:'center'});
      const b=card.querySelector('[data-module-chat-tristate="on"]').getBoundingClientRect();
      const st=card.querySelector('[data-module-state]').getBoundingClientRect();
      const lb=card.querySelector('.module-control-row__label').getBoundingClientRect();
      return {state:{x:st.left+st.width/2,y:st.top+st.height/2}, label:{x:lb.left+lb.width/2,y:lb.top+lb.height/2}, btn:{x:b.left+b.width/2,y:b.top+b.height/2}};
    }""")
    page.wait_for_timeout(200)
    page.mouse.click(geo["state"]["x"], geo["state"]["y"])
    page.wait_for_timeout(1200)
    posts_after_state = list(posts)
    page.mouse.click(geo["label"]["x"], geo["label"]["y"])
    page.wait_for_timeout(1200)
    print(json.dumps({"geo":geo, "posts_after_state":posts_after_state, "posts_after_label":posts}, ensure_ascii=False, indent=2))
    ctx.close(); browser.close()
httpd.shutdown()
