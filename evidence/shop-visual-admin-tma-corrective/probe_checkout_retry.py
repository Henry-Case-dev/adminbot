"""Run from repo root with Playwright, Chromium and the shop web test dependencies.

Use the rendered shop harness for shell fixtures, the production ASGI routes
and service for catalog/checkout/orders, and the in-memory Telegram boundary.
"""
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'evidence/shop-visual-admin-tma/harness'))
import render_shop as H
from tests import test_shop_web as web

OUT = Path(__file__).parent.resolve() / 'checkout-retry'
OUT.mkdir(exist_ok=True)


def run(browser, origin, name, width, height):
    values = web._dynamic_catalog_values()
    values['shop.products.personality.pricing_mode'] = 'tiers'
    scope = web.ShopScope(chat_id=web.CHAT_ID, root={'overrides': values}, source='chat')
    h = web._Harness(catalog=web.ShopCatalog(scope=scope, settings=web.MappingSettings(values)))
    revisions, attempts, errors = [], [], []

    def intercept(route):
        req = route.request
        url = urlsplit(req.url)
        if not req.url.startswith(origin + '/'):
            return route.abort()
        if url.path == '/static/vendor/telegram-web-app.js':
            return route.fulfill(content_type='application/javascript', body='/* TMA_STUB */')
        if url.path == '/api/me':
            return route.fulfill(json=dict(H.M.ME_JSON, telegram_id=web.USER_ID,
                                           role_name='user', is_global_admin=False, permissions={}))
        if url.path not in ('/api/shop/catalog', '/api/shop/checkout', '/api/shop/orders'):
            if url.path.startswith('/api/'):
                return H._fulfill(route, {'failures': errors})
            return route.continue_()
        headers = {k: v for k, v in req.headers.items() if k in
                   ('x-telegram-init-data', 'x-chat-id', 'content-type')}
        print(url.path, headers.get('x-chat-id'), flush=True)
        if url.path.endswith('/checkout'):
            assert headers.get('x-chat-id') == str(web.CHAT_ID)
        response = client.request(req.method, url.path, headers=headers, content=req.post_data)
        body = response.json()
        if url.path.endswith('/catalog'):
            revisions.append(next(p['revision'] for p in body['products'] if p['key'] == 'personality'))
        elif url.path.endswith('/checkout'):
            attempts.append(dict(request=req.post_data_json, http=response.status_code,
                                 result=body.get('status') or body['detail']['code'],
                                 order=body.get('order_id'), orders=len(h.store.list_all()),
                                 ledger=len(h.ledger._entries), jobs=len(h.queue.jobs),
                                 invoices=[i['prices'][0].amount for i in h.bot.invoices]))
            print(name, attempts[-1], flush=True)
        route.fulfill(status=response.status_code, json=body)

    mobile = name == 'mobile'
    with web.pytest.MonkeyPatch.context() as mp, web._admin_client(mp, h) as client, \
            browser.new_context(viewport=dict(width=width, height=height),
                                is_mobile=mobile, has_touch=mobile) as context:
        context.route('**/*', intercept)
        context.add_init_script(H.M.TMA_STUB.replace(str(web.ADMIN_ID), str(web.USER_ID)) +
            f"\nlocalStorage.setItem('adminbot.active_chat_id', '{web.CHAT_ID}');" +
            f"\nTelegram.WebApp.initData='{web.make_init_data(web.USER_ID)}';" +
            "sessionStorage.setItem('adminbot.initData', Telegram.WebApp.initData);" +
            '\nwindow.invoices=[]; Telegram.WebApp.isVersionAtLeast=()=>true;' +
            'Telegram.WebApp.openInvoice=link=>invoices.push(link);')
        page = context.new_page()
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.set_default_timeout(7000)
        page.goto(origin + '/web/index.html#/shop')
        product = page.locator('[data-shop-product="personality"]')
        confirm = page.locator('[data-shop-confirm]')
        product.click()
        page.locator('[data-shop-checkout] .btn-ghost').filter(has_text='Отмена').click()
        assert not confirm.count() and not attempts
        product.click()
        page.locator('[data-shop-tier]').filter(has_text='10 ★').click()
        text = 'Спокойный ведущий с короткими ответами'
        page.locator('[data-shop-personality-text]').fill(text)
        old = confirm.inner_text()
        assert old == 'Оплатить 10 ★', page.locator('[data-shop-checkout]').inner_text()
        values['shop.products.personality.tiers'][0]['price_xtr'] = 17
        confirm.click()
        product.filter(has_text='17 ★').wait_for()
        notice = page.locator('[data-shop-notice]').inner_text()
        assert not confirm.count() and len(attempts) == 1 and attempts[0]['http'] == 409
        assert not h.store.list_all() and not h.ledger._entries and not h.bot.invoices
        assert not h.grants.issued and not h.queue.jobs and not page.evaluate('window.invoices')
        page.screenshot(path=OUT / f'{name}-conflict.png')
        product.click()
        new = confirm.inner_text()
        assert new == 'Оплатить 17 ★' and len(attempts) == 1
        assert page.locator('[data-shop-personality-text]').input_value() == text
        page.screenshot(path=OUT / f'{name}-retry.png')
        confirm.click()
        page.locator('[data-shop-order-status]').wait_for()
        assert len(attempts) == 2 and attempts[1]['result'] == 'invoice_created'
        assert revisions[0] != revisions[-1]
        assert [a['request']['expected_config_revision'] for a in attempts] == [revisions[0], revisions[-1]]
        assert attempts[1]['invoices'] == [17] and len(h.store.list_all()) == 1
        assert not h.ledger._entries and not h.queue.jobs and not h.grants.issued
        assert page.evaluate('window.invoices') == ['https://t.me/$test-invoice']
        status = page.locator('[data-shop-order-status]').inner_text()
        assert status == 'Ожидаю оплату', status
        assert page.locator('[data-shop-order]').get_attribute('data-shop-order') == attempts[1]['order']
        assert not errors, errors
        page.screenshot(path=OUT / f'{name}-orders.png')
        return dict(viewport=[width, height], notice=notice, buttons=[old, new],
                    revisions=revisions, attempts=attempts, status=status, errors=errors)


if __name__ == '__main__':
    subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--', 'web'], check=True)
    report = {'candidate': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()}
    H.PORT = 0
    server = H._start_server()
    try:
        origin = f'http://127.0.0.1:{server.server_port}'
        print(report, origin, flush=True)
        with sync_playwright() as p, p.chromium.launch(executable_path='/usr/bin/chromium') as browser:
            report['desktop'] = run(browser, origin, 'desktop', 1440, 900)
            report['mobile'] = run(browser, origin, 'mobile', 390, 844)
        (OUT / 'results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    finally:
        server.shutdown()
        server.server_close()
