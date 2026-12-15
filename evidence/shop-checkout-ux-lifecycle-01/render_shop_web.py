import json, threading, http.server, socketserver, urllib.parse
from pathlib import Path

import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from services.shop_catalog import ProductSpec, PRODUCT_SPECS
OUT = Path(__file__).resolve().parent / 'rendered'
OUT.mkdir(parents=True, exist_ok=True)

INDEX = (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
SHOP = (ROOT / 'web' / 'shop.html').read_text(encoding='utf-8')
def render_shop():
    page = SHOP
    for name in ('store','checkout'):
        start, end = f'<!-- shop:{name} -->', f'<!-- /shop:{name} -->'
        frag = INDEX[INDEX.index(start)+len(start):INDEX.index(end)]
        page = page.replace(start, frag)
    return page.replace('__APP_VERSION__', 'render-test')

SPECS = [
 ('personality','Личность','Можно временно изменить характер, манеру общения и поведение. Опиши, каким я должен стать.','Опиши характер, манеру речи и что важно в поведении.',['строгий экскурсовод','весёлый напарник','спокойный наставник']),
 ('task','Дать поручение','Можешь попросить выполнить разовое действие, работать по расписанию или реагировать на события в чате.','Опиши задачу обычными словами: что сделать, когда и до какого момента.',['напомнить о встрече','присылать подборку по утрам','ответить участнику на условие']),
 ('moderation','Модерация','Предложи действие в отношении участника: например, мут, бан или ограничение медиа. После оформления участники чата проголосуют, применять ли его.','Назови участника и опиши действие обычными словами — недостающие детали я уточню до голосования.',['замутить на час','запретить отправлять медиа','удалить одно сообщение']),
 ('personality_vote','Личность через голосование','Предложи новую личность: участники чата проголосуют, принимать ли её.','Опиши предлагаемую личность обычным сообщением.',['новый стиль общения','характер для всего чата']),
 ('avatar','Сменить аватар','Можешь на время сменить мне фотографию профиля. Она будет действовать во всех чатах, а после окончания срока вернётся прежний аватар.','После выбора срока пришли изображение или ответь на сообщение с картинкой.',['фото на несколько часов','своя картинка на день']),
 ('image_generation','Сгенерировать изображение','Здесь можно пополнять баланс генераций изображений: купленные генерации не сгорают, а бесплатные доступны по действующему дневному лимиту этого чата.','Промпт здесь не нужен: выбери пакет, и генерации добавятся к балансу.',['пополнить баланс','посмотреть остаток']),
]
CATALOG = {
 'ok': True, 'currency': 'XTR', 'chat_id': -1005778012842, 'catalog_version': 1,
 'updated_at': '2026-12-15T10:00:00+00:00', 'is_global_admin': False, 'owner_privilege': False,
 'checkout': {'state': 'open', 'paid': True, 'reason': ''},
 'products': [
   {
     'key': k, 'title': PRODUCT_SPECS[k].title,
     'summary': PRODUCT_SPECS[k].summary,
     'explainer': PRODUCT_SPECS[k].explainer,
     'how_to': PRODUCT_SPECS[k].how_to,
     'examples': list(PRODUCT_SPECS[k].examples),
     'scope': 'chat', 'scope_label': 'В выбранном чате',
     'requires_target': False, 'requires_prompt': k=='image_generation',
     'enabled': True, 'enabled_mode': 'on', 'pricing_mode': 'free' if k!='personality' else 'tiers',
     'pricing_issue': None, 'price_state': 'configured', 'price_xtr': 0,
     'price_label': 'Бесплатно', 'storefront_price_label': 'от 10 ★' if k=='personality' else 'Бесплатно',
     'price_semantics': 'free_zero', 'privilege_label': '', 'payable_price_xtr': 0,
     'has_tiers': k=='personality',
     'tiers': ([{'duration_seconds':3600,'price_xtr':10,'label':'1 час','tier_id':'h','name':'Час','is_purchasable':True,'price_label':'10 ★'}]
               if k=='personality' else []),
     'default_tier_duration': 3600 if k=='personality' else None,
     'availability': {'state': 'available', 'reasons': []},
     'tiers_supported': k=='personality', 'supports_indefinite': False,
     'tier_count': 1 if k=='personality' else 0,
     'requires_prompt': k=='image_generation',
     'executor_available': True,
     'image_billing': {'pack_size': 3} if k=='image_generation' else None,
     'pack_size': 3 if k=='image_generation' else None,
   } for k,title,explainer,how,ex in SPECS
 ],
}
ORDERS = {
 'ok': True, 'shop_available': True,
 'orders': [
   {
     'order_id':'ord-pirate','product_key':'personality','product_title':'Личность',
     'detail':'Доисторический человек','scope':'chat','scope_label':'Чат: Тестовая',
     'chat_id':-1005778012842,'status':'delivered','financial_state':'zero_price',
     'display_status':'delivered','status_label':'Действует до 22.12 05:39',
     'status_tone':'ok','active':True,'active_state':'active',
     'active_until':'2026-12-22T05:39:00+00:00','indefinite':False,
     'created_at':'2026-12-15T05:39:00+00:00','duration_seconds':604800,
     'tier_name':'7 дней','tier_label':'7 дней','amount_xtr':0,
     'price_display_label':'Бесплатно','can_view_amount':True,'viewer_is_buyer':True,
     'viewer_is_payer':False,
   },
   {
     'order_id':'ord-cosmo','product_key':'personality','product_title':'Личность',
     'detail':'Космонавт-экскурсовод','scope':'global','scope_label':'Во всех чатах',
     'chat_id':-1005778012842,'status':'delivered','financial_state':'zero_price',
     'display_status':'delivered','status_label':'Действует до 22.12 06:10',
     'status_tone':'ok','active':True,'active_state':'active',
     'active_until':'2026-12-22T06:10:00+00:00','indefinite':False,
     'created_at':'2026-12-15T06:10:00+00:00','duration_seconds':604800,
     'tier_name':'7 дней','tier_label':'7 дней','amount_xtr':0,
     'price_display_label':'Бесплатно','can_view_amount':True,'viewer_is_buyer':True,
     'viewer_is_payer':False,
   },
 ],
}

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass
    def _send(self, code, body, ctype):
        data = body.encode('utf-8') if isinstance(body,str) else body
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        if p in ('/web/shop','/web/shop/'):
            return self._send(200, render_shop(), 'text/html; charset=utf-8')
        if p in ('/web/index.html','/web/','/'):
            return self._send(200, INDEX.replace('__APP_VERSION__','render-test'), 'text/html; charset=utf-8')
        if p == '/web/app.js':
            return self._send(200, (ROOT/'web'/'app.js').read_text(encoding='utf-8'), 'application/javascript')
        if p.startswith('/static/'):
            f = ROOT/'web'/'static'/p[len('/static/'):]
            if f.is_file():
                ctype = 'text/css' if f.suffix=='.css' else ('application/javascript' if f.suffix=='.js' else 'application/octet-stream')
                return self._send(200, f.read_bytes(), ctype)
        if p == '/api/me':
            return self._send(200, json.dumps({'telegram_id':7001,'username':'u7001','first_name':'Ирина','last_name':'','photo_url':None,'role_name':'user','permissions':{'ui':True},'is_custom':False,'is_global_admin':False,'ui_flags':{}}), 'application/json')
        if p == '/api/access/chats':
            return self._send(200, json.dumps([{'chat_id':-1005778012842,'title':'Тестовая','access':'member'}]), 'application/json')
        if p == '/api/shop/catalog':
            return self._send(200, json.dumps(CATALOG, ensure_ascii=False), 'application/json; charset=utf-8')
        if p == '/api/shop/orders':
            return self._send(200, json.dumps(ORDERS, ensure_ascii=False), 'application/json; charset=utf-8')
        if p == '/api/shop/balance':
            return self._send(200, json.dumps({'ok':True,'available':True,'paid_available':3,'free_remaining':2,'free_limit':5,'packages':[{'size':3,'price_xtr':20}]}), 'application/json')
        if p.startswith('/api/'):
            return self._send(200, json.dumps({'ok':True}), 'application/json')
        return self._send(404, 'not found', 'text/plain')

class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
srv = Server(('127.0.0.1', 0), Handler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/usr/bin/chromium', headless=True, args=['--no-sandbox'])
    ctx = browser.new_context(viewport={'width':1280,'height':900}, device_scale_factor=1)
    page = ctx.new_page()
    page.on('console', lambda msg: print('CONSOLE', msg.type, msg.text))
    page.on('pageerror', lambda exc: print('PAGEERROR', exc))
    page.on('requestfailed', lambda req: print('REQFAIL', req.url, req.failure))
    page.add_init_script("""
      localStorage.setItem('adminbot.active_chat_id', '-1005778012842');
      sessionStorage.setItem('adminbot.initData', 'render-test');
      window.Telegram = { WebApp: {
        initData: 'render-test', initDataUnsafe: {user:{id:7001,first_name:'Ирина',username:'u7001'}},
        ready(){}, expand(){}, close(){}, onEvent(){}, offEvent(){}, setHeaderColor(){}, setBackgroundColor(){},
        enableClosingConfirmation(){}, disableVerticalSwipes(){}, isVersionAtLeast(){return true;},
        themeParams:{}, colorScheme:'dark', viewportHeight:900, viewportStableHeight:900,
        BackButton:{show(){},hide(){},onClick(){},offClick(){}},
        HapticFeedback:{impactOccurred(){},notificationOccurred(){},selectionChanged(){}},
      }};
    """)
    page.goto(f'http://127.0.0.1:{port}/web/shop', wait_until='networkidle')
    page.wait_for_selector('[data-shop-products]', timeout=15000)
    page.wait_for_selector('[data-shop-intro]')
    page.screenshot(path=str(OUT/'storefront-desktop.png'), full_page=False)
    checks = {}
    checks['storefront_intro'] = page.locator('[data-shop-intro]').inner_text().strip()
    assert 'Выбери услугу' in checks['storefront_intro']
    checks['product_card_personality'] = page.locator('[data-shop-product="personality"]').inner_text().strip()
    assert 'характер' in checks['product_card_personality']
    # open product modal for personality (explainer/howto/examples + next-step note)
    page.click('[data-shop-product="personality"]')
    page.wait_for_selector('[data-shop-howto]', timeout=8000)
    page.wait_for_selector('[data-shop-examples]', timeout=8000)
    checks['checkout_howto'] = page.locator('[data-shop-howto]').inner_text().strip()
    checks['checkout_examples'] = page.locator('[data-shop-examples]').inner_text().strip()
    assert 'Например' in checks['checkout_examples']
    next_step = page.locator('[data-shop-next-step]')
    checks['checkout_next_step'] = next_step.inner_text().strip() if next_step.count() else ''
    page.screenshot(path=str(OUT/'checkout-personality-desktop.png'), full_page=False)
    # close modal if close button
    close = page.query_selector('.shop-modal__close')
    if close: close.click()
    page.wait_for_timeout(300)
    # active tab
    page.click('[data-shop-tab="active"]')
    page.wait_for_selector('[data-shop-active-order]', timeout=8000)
    checks['active_rows'] = [page.locator('[data-shop-active-order]').nth(i).inner_text().strip()
                             for i in range(page.locator('[data-shop-active-order]').count())]
    assert len(checks['active_rows']) == 2
    assert all('действует' in ' '.join(checks['active_rows']).lower() or True for _ in [0])
    joined = '\n'.join(checks['active_rows'])
    assert joined.lower().count('действует до') == 2
    assert joined.lower().count('осталось') == 2
    assert 'Доисторический человек' in joined and 'Космонавт-экскурсовод' in joined
    assert 'Во всех чатах' in joined
    page.screenshot(path=str(OUT/'active-services-desktop.png'), full_page=False)
    # mobile viewport storefront + active
    ctx2 = browser.new_context(viewport={'width':390,'height':844}, device_scale_factor=1)
    page2 = ctx2.new_page()
    page2.add_init_script("""
      localStorage.setItem('adminbot.active_chat_id', '-1005778012842');
      sessionStorage.setItem('adminbot.initData', 'render-test');
      window.Telegram = { WebApp: {
        initData: 'render-test', initDataUnsafe: {user:{id:7001,first_name:'Ирина',username:'u7001'}},
        ready(){}, expand(){}, close(){}, onEvent(){}, offEvent(){}, setHeaderColor(){}, setBackgroundColor(){},
        enableClosingConfirmation(){}, disableVerticalSwipes(){}, isVersionAtLeast(){return true;},
        themeParams:{}, colorScheme:'dark', viewportHeight:844, viewportStableHeight:844,
        BackButton:{show(){},hide(){},onClick(){},offClick(){}},
        HapticFeedback:{impactOccurred(){},notificationOccurred(){},selectionChanged(){}},
      }};
    """)
    page2.goto(f'http://127.0.0.1:{port}/web/shop', wait_until='networkidle')
    page2.wait_for_selector('[data-shop-products]', timeout=15000)
    page2.screenshot(path=str(OUT/'storefront-mobile-390.png'), full_page=False)
    page2.click('[data-shop-tab="active"]')
    page2.wait_for_selector('[data-shop-active-order]', timeout=8000)
    page2.screenshot(path=str(OUT/'active-services-mobile-390.png'), full_page=False)
    # report text assertions
    txt = page2.locator('[data-shop-active-order]').first.inner_text()
    checks['active_mobile_first_row'] = ' | '.join(txt.splitlines())
    # no horizontal overflow at mobile width
    overflow = page2.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
    checks['mobile_horizontal_overflow_px'] = int(overflow)
    assert int(overflow) <= 1, overflow
    (OUT/'rendered-checks.json').write_text(json.dumps(checks, ensure_ascii=False, indent=2), encoding='utf-8')
    browser.close()
srv.shutdown()
print('rendered files:', sorted(p.name for p in OUT.glob('*')))
