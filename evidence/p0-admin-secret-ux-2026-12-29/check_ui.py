"""Run with PYTHONPATH=. from a clean checkout; pass output dir for screenshots & temporary SQLite."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import types

os.environ['ADMINBOT_SKIP_DOTENV'] = '1'
import httpx
import uvicorn
from playwright.sync_api import sync_playwright, expect
from services import hot_config, mca_random_source as random
from services.config_cache import ConfigCache
from services.database import DatabaseService
from services.llm_client import LLMClient
from tests.test_chat_keys import _FakeConn as ChatConn
from tests.test_webapp_api import ADMIN_ID, USER_ID, TEST_TOKEN, make_init_data, _FakeConn, _FakePg
from web.api import deps, routes
from web.app import create_app

out = Path(sys.argv[1])
origin = 'http://127.0.0.1:28974'
candidate = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
checks = []
seen = []
values = set()
dialogs = []


class Conn(_FakeConn):
    """Keep the existing PG test doubles; let re-reads observe committed rows."""
    def __init__(self):
        rows = {'models.llm_base_url': 'https://provider.invalid/v1',
                'models.llm_model_name': 'local-model', 'keys.llm_api_key': secrets.token_hex(),
                'keys.random_quantum_api_key': '', 'keys.random_ibm_api_key': '',
                'keys.random_ibm_crn': '', 'memory.random_enabled': True}
        super().__init__(settings_rows=[dict(key=k, value=v, category=k.split('.')[0], updated_at=None)
                                        for k, v in rows.items()],
                         role_rows=[dict(role_name='admin', permissions={'wildcard': True}, is_custom=False),
                                    dict(role_name='user', permissions={}, is_custom=False)],
                         admin_rows=[dict(telegram_id=ADMIN_ID, role_name='admin', added_by=None,
                                          created_at='2026-08-30T00:00:00+00:00')])
        self.chat = ChatConn()
        values.add(rows['keys.llm_api_key'])

    async def fetchrow(self, sql, *args):
        if 'FROM chat_keys' in sql:
            return await self.chat.fetchrow(sql, *args)
        return await super().fetchrow(sql, *args)

    async def fetch(self, sql, *args):
        if 'FROM chat_keys' in sql:
            return await self.chat.fetch(sql, *args)
        return await super().fetch(sql, *args)

    async def execute(self, sql, *args):
        if 'INTO chat_keys' in sql or 'FROM chat_keys' in sql or 'INTO chat_lore_history' in sql:
            return await self.chat.execute(sql, *args)
        if 'INSERT INTO bot_settings' in sql:
            for row in self._settings_rows:
                if row['key'] == args[0]:
                    row['value'] = json.loads(args[1])
        return await super().execute(sql, *args)


def serve(ready):
    async def run():
        global server, cache, loop
        loop = asyncio.get_running_loop()
        cache = ConfigCache(pg=_FakePg(Conn()), retry_attempts=1, retry_delay=0)
        await cache.init()
        hot_config.set_config_cache(cache)
        deps.settings = types.SimpleNamespace(API_TOKEN=TEST_TOKEN)
        db = DatabaseService(str(out / 'test.db'))
        await db.initialize()
        random.bind_db(db)
        app = create_app(cache)
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=28974, log_level='error'))
        job = asyncio.create_task(server.serve())
        try:
            while not server.started and not job.done():
                await asyncio.sleep(.05)
            ready.set()
            await job
        finally:
            await db.close()
    asyncio.run(run())


async def provider(client, request, **kwargs):
    if request.url.host == 'provider.invalid':
        key = request.headers['Authorization'].removeprefix('Bearer ')
        seen.append(('chat', key))
        if key == bad:
            return httpx.Response(401, json={'error': {'code': 'invalid_api_key', 'message': key}}, request=request)
        return httpx.Response(200, json={'choices': [{'message': {'content': 'pong'}}]}, request=request)
    if request.url.host == random.ANU_HOST:
        key = request.headers[random.ANU_HEADER]
        seen.append(('anu', key))
        if key == bad:
            return httpx.Response(401, request=request)
        n = int(request.url.params['length'])
        return httpx.Response(200, json={'success': True, 'length': n, 'type': request.url.params['type'],
                                         'data': [i % 256 for i in range(n)]}, request=request)
    raise RuntimeError('external HTTP blocked')


def browser_path(browser, width, height, role):
    global bad
    user = USER_ID if role == 'chat' else ADMIN_ID
    bad, good = secrets.token_hex(), secrets.token_hex()
    values.update((good, bad))
    ctx = browser.new_context(viewport={'width': width, 'height': height}, is_mobile=width < 500,
                              has_touch=width < 500, reduced_motion='reduce')
    sdk = '''window.Telegram={WebApp:{initData:%s,initDataUnsafe:{user:{id:%d,first_name:'A'}},
        platform:'android', version:'9.0',colorScheme:'dark',themeParams:{},isExpanded:true,
        ready(){},expand(){},close(){},setHeaderColor(){},setBackgroundColor(){},setBottomBarColor(){},
        disableVerticalSwipes(){},enableClosingConfirmation(){},onEvent(){},offEvent(){},
        BackButton:{show(){},hide(){},onClick(){},offClick(){}},HapticFeedback:{impactOccurred(){}}}};''' % (
            json.dumps(make_init_data(user)), user)
    def route(r):
        if not r.request.url.startswith(origin + '/'):
            return r.abort()
        if '/static/vendor/telegram-web-app.js' in r.request.url:
            return r.fulfill(body=sdk, content_type='application/javascript')
        return r.continue_()
    ctx.route('**/*', route)
    page = ctx.new_page()
    page.set_default_timeout(6500)
    def on_dialog(d):
        dialogs.append(d.message)
        d.accept()
    page.on('dialog', on_dialog)
    errors, responses, api_bodies = [], [], []
    page.on('pageerror', lambda e: errors.append(type(e).__name__))
    page.on('response', lambda r: responses.append(r) if '/api/' in r.url else None)
    prefix = f'{role}-{width}'
    chat = role == 'chat'
    editor = page.locator('[data-own-key-editor]' if chat else '[data-random-provider="anu"]')
    field = editor.locator('.secret-field__input')
    test = editor.locator('[data-own-key-test]' if chat else '[data-random-check]')
    save = page.locator('[data-own-key-save]' if chat else '[data-save-action="save"]:visible').first
    result = editor.locator('[data-own-key-result]' if chat else '[data-random-check-result]')
    def open_form():
        page.goto('about:blank')
        page.goto(origin + ('/web/#/ai/llm' if chat else '/web/#/modules/random'))
        if not chat:
            page.locator('[data-workspace-tab="settings"]').click()
            page.locator('[data-random-provider-details] > summary').click()
        field.wait_for()
        field.scroll_into_view_if_needed()
    def screenshot(label):
        page.wait_for_timeout(250)
        editor.evaluate("e => e.scrollIntoView({block:'center'})")
        page.screenshot(path=out / f'{prefix}-{label}.png')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert editor.evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        assert field.evaluate('e=>{const r=e.getBoundingClientRect(); const p=e.closest(".secret-field__wrap").getBoundingClientRect(); return r.left>=p.left-1 && r.right<=p.right+1;}')
    def runtime():
        if chat:
            client = LLMClient('https://provider.invalid/v1', '', 'local-model', '')
            return asyncio.run_coroutine_threadsafe(client._resolve_api_key(user), loop).result(5)
        return random.get_service()._resolve_key()
    def check_private(value, *, html=True):
        assert value not in page.evaluate('document.body.innerText'), 'секрет в тексте страницы'
        assert value not in page.evaluate('JSON.stringify([localStorage,sessionStorage])'), 'секрет в storage'
        for response in responses:
            assert value not in response.url, 'секрет в URL'
        if html:
            assert value not in page.content(), 'секрет в HTML'
    try:
        print('open', prefix, flush=True)
        routes.reset_llm_test_rate_limit()
        open_form()
        initial = runtime()
        old_mask = field.input_value()
        field.fill(bad)
        expect(field).to_have_attribute('type', 'password')
        eye = editor.locator('.secret-field__reveal')
        expect(eye).to_have_count(1)
        eye.click()
        expect(field).to_have_attribute('type', 'text')
        eye.click()
        with page.expect_response(lambda r: r.url.endswith('/config/keys/own/test' if chat else '/random/test')) as probe:
            test.click()
        assert probe.value.ok and bad not in probe.value.text()
        result.wait_for()
        assert seen[-1] == (role, bad) and runtime() == initial
        assert ('авторизации' in editor.inner_text()) if chat else ('отклонён' in editor.inner_text())
        expect(field).to_have_value(bad)
        check_private(bad, html=False)
        screenshot('rejected')
        # Реальный пользователь читает ошибку и вводит новый ключ не мгновенно;
        # выдерживаем backoff провайдера после отклонённого черновика (2с).
        page.wait_for_timeout(2200)
        # Очистка нового ввода возвращает маску/пустое состояние и скрывает глаз.
        field.fill('')
        expect(field).to_have_value(old_mask)
        expect(eye).to_have_count(0)
        assert bad not in page.content(), 'несохранённый ввод остался в HTML'
        if not chat:
            # Отмена черновика: поле и рабочая конфигурация не меняются.
            field.click()
            page.keyboard.insert_text('cancel-me')
            expect(field).to_have_value('cancel-me')
            page.locator('[data-save-action="cancel"]:visible').click()
            expect(field).to_have_value(old_mask)
            assert runtime() == initial
        else:
            # Уход с формы теряет несохранённый черновик, сохранённый ключ не меняется.
            field.click()
            page.keyboard.insert_text('cancel-me')
            expect(field).to_have_value('cancel-me')
            open_form()
            expect(field).to_have_value(old_mask)
            assert runtime() == initial
        field.click()
        page.keyboard.insert_text(good)
        assert field.input_value() == good
        with page.expect_response(lambda r: r.request.method == ('PUT' if chat else 'POST') and
                                  r.url.endswith('/config/keys/own' if chat else '/config')) as saved:
            save.click()
        assert saved.value.ok
        saved_body = saved.value.text()
        assert good not in saved_body and bad not in saved_body
        mask = '•' * 8 + good[-4:]
        expect(field).to_have_value(mask)
        assert runtime() == good
        expect(eye).to_have_count(0)
        check_private(good)
        open_form()
        expect(field).to_have_value(mask)
        # Маска не редактируется Backspace-ом как значение.
        field.click()
        page.keyboard.press('Backspace')
        expect(field).to_have_value(mask)
        routes.reset_llm_test_rate_limit()
        with page.expect_response(lambda r: r.url.endswith('/config/keys/own/test' if chat else '/random/test')) as probe2:
            test.click()
        assert probe2.value.ok and good not in probe2.value.text()
        result.wait_for()
        assert seen[-1] == (role, good)
        assert ('Доступна' in editor.inner_text()) if chat else ('подключение работает' in editor.inner_text())
        check_private(good)
        screenshot('saved')
        # Явный подтверждаемый отзыв вне поля ввода.
        if chat:
            editor.locator('details summary', has_text='Управление подключением').click()
            revoke = editor.locator('[data-own-key-revoke]')
            revoke.wait_for()
            assert revoke.evaluate("e => !e.closest('.secret-field__wrap')")
            with page.expect_response(lambda r: r.request.method == 'DELETE'
                                      and r.url.endswith('/config/keys/own/keys.llm_api_key')) as revoked:
                revoke.click()
        else:
            actions = editor.locator('.secret-field__actions')
            actions.locator('summary').click()
            revoke = actions.locator('button')
            revoke.wait_for()
            assert revoke.evaluate("e => !e.closest('.secret-field__wrap')")
            with page.expect_response(lambda r: r.request.method == 'POST'
                                      and r.url.endswith('/config')) as revoked:
                revoke.click()
        assert revoked.value.ok and good not in revoked.value.text()
        expect(field).to_have_value('')
        expect(eye).to_have_count(0)
        assert runtime() == initial
        assert dialogs, 'отзыв должен требовать подтверждения'
        check_private(good)
        for response in responses:
            if response.request.method in ('POST', 'PUT'):
                assert '••••' not in (response.request.post_data or '')
            assert not any(value in response.url for value in values)
        storage = page.evaluate('JSON.stringify([localStorage,sessionStorage])')
        assert not any(value in storage for value in values)
        assert not errors, errors
        checks.append(dict(scenario=prefix, draft_rejected=True, unchanged_runtime=True,
                           draft_cleared_restores_mask=True, cancel_keeps_working=True,
                           saved_key_applied=True, reopened_mask=True, saved_probe=True,
                           mask_backspace_safe=True, revoke_confirmed=True,
                           revoked_fallback=True, no_secret_leaks=True))
    except Exception:
        print('failure', prefix, 'errors', errors, 'route', page.evaluate('location.hash'),
              'fields', field.count(), 'status', [(r.url.split('?')[0].split('/api/')[-1], r.status)
                                                   for r in responses if r.status >= 400][:6], flush=True)
        page.screenshot(path=out / f'failure-{prefix}.png', mask=[field])
        raise
    finally:
        ctx.close()


if __name__ == '__main__':
    httpx.AsyncClient.send = provider
    ready = threading.Event()
    t = threading.Thread(target=serve, args=(ready,), daemon=True)
    t.start()
    assert ready.wait(20)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path='/usr/bin/chromium')
            for width, height in ((1440, 900), (1280, 900), (390, 844), (320, 760)):
                for role in ('chat', 'anu'):
                    browser_path(browser, width, height, role)
            browser.close()
        (out / 'checks.json').write_text(json.dumps(dict(candidate=candidate, checks=checks), indent=2, ensure_ascii=False))
    finally:
        server.should_exit = True
        t.join(10)
