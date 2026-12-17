#!/usr/bin/env python3
"""SHOP-SETTINGS-UX-CORRECTIVE-01 isolated browser acceptance (A-D).

Runs the real candidate FastAPI app via scripts/stand.py and Chromium.
Only PostgreSQL/Telegram/Stars/LLM boundaries are isolated stand shims.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT_SCRIPT = Path(__file__).resolve()
EVIDENCE = ROOT_SCRIPT.parents[1]
WORKTREE = ROOT_SCRIPT.parents[3]
BASE_TMP = Path('/tmp/opencode/shop-ux-362/ev')

CHECKS: list[dict] = []
SHOTS: list[str] = []
CAPTURED: dict = {}


def check(name, ok, detail=None):
    ok = bool(ok)
    CHECKS.append({'check': name, 'ok': ok,
                   'detail': None if ok else detail})
    if not ok:
        print('FAIL ' + name + ': ' + str(detail)[:800], flush=True)
    return ok


def api(base, meta, method, path, *, owner=True, chat_id=None, body=None,
        timeout=30):
    init = meta['init_data_owner'] if owner else meta['init_data_buyer']
    headers = {'X-Telegram-Init-Data': init}
    if chat_id is not None:
        headers['X-Chat-Id'] = str(chat_id)
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw) if raw else {}
        except Exception:
            payload = {'raw': raw.decode('utf-8', 'replace')[:300]}
        return exc.code, payload


def wait_state(base, predicate, timeout=20.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base + '/__stand__/state',
                                        timeout=5) as resp:
                last = json.loads(resp.read())
            if predicate(last):
                return last
        except Exception:
            pass
        time.sleep(0.15)
    return last


class Stand:
    def __init__(self, root: Path, port: int):
        self.root = root
        self.port = port
        self.proc = None
        self.base = f'http://127.0.0.1:{port}'
        self.meta = None

    def start(self):
        self.root.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env['ADMINBOT_SKIP_DOTENV'] = '1'
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        log = open(self.root / 'stand.log', 'ab')
        self.proc = subprocess.Popen(
            [sys.executable,
             str(EVIDENCE / 'scripts' / 'stand.py'),
             '--worktree', str(WORKTREE),
             '--root', str(self.root),
             '--port', str(self.port)],
            cwd=str(WORKTREE), env=env, stdout=log, stderr=subprocess.STDOUT)
        deadline = time.time() + 45
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(self.base + '/__stand__/health',
                                            timeout=2) as resp:
                    if resp.status == 200:
                        self.meta = json.loads(
                            (self.root / 'meta.json').read_text(
                                encoding='utf-8'))
                        return
            except Exception:
                if self.proc.poll() is not None:
                    break
            time.sleep(0.25)
        tail = (self.root / 'stand.log').read_text(
            encoding='utf-8', errors='replace')[-2000:]
        raise RuntimeError('stand did not start: ' + tail)

    def stop(self):
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=10)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None

    def state(self):
        with urllib.request.urlopen(self.base + '/__stand__/state',
                                    timeout=10) as resp:
            return json.loads(resp.read())

    def values(self):
        return (self.state().get('values') or {})


def init_script(meta, init, chat_id=None, global_scope=False):
    uid = meta['owner_id'] if init == meta['init_data_owner'] else meta['buyer_id']
    script = (
        "try { sessionStorage.setItem('adminbot.initData', " + json.dumps(init) +
        "); sessionStorage.setItem('initParams', JSON.stringify({tgWebAppData: " +
        json.dumps(init) + "})); window.Telegram={WebApp:{initData:" +
        json.dumps(init) + ",initDataUnsafe:{user:{id:" + str(uid) +
        "}},ready(){},expand(){},close(){},onEvent(){},offEvent(){},"
        "setHeaderColor(){},setBackgroundColor(){},enableClosingConfirmation(){},"
        "disableVerticalSwipes(){},isVersionAtLeast(){return true;},"
        "themeParams:{},colorScheme:'dark',viewportHeight:innerHeight,"
        "viewportStableHeight:innerHeight,BackButton:{show(){},hide(){},"
        "onClick(){},offClick(){}},HapticFeedback:{impactOccurred(){},"
        "notificationOccurred(){},selectionChanged(){}} }}; ")
    if chat_id is not None and not global_scope:
        script += ("localStorage.setItem('adminbot.active_chat_id', " +
                   json.dumps(str(chat_id)) + "); ")
    else:
        script += "localStorage.removeItem('adminbot.active_chat_id'); "
    script += "} catch(e){}"
    return script


def open_ctx(browser, meta, *, owner=True, chat_id=None, width=1440,
             height=900, global_scope=False):
    init = meta['init_data_owner'] if owner else meta['init_data_buyer']
    ctx = browser.new_context(
        viewport={'width': width, 'height': height},
        timezone_id='Asia/Yekaterinburg',
        is_mobile=width < 500, has_touch=width < 500)
    ctx.add_init_script(init_script(meta, init, chat_id,
                                    global_scope=global_scope))
    page = ctx.new_page()
    errs = []
    page.on('pageerror', lambda e: errs.append(str(e)[:500]))
    return ctx, page, errs


def wait_app(page):
    page.wait_for_function(
        "() => window.__adminbotVm && window.__adminbotVm.me "
        "&& window.__adminbotVm.accessChats "
        "&& window.__adminbotVm.accessChats.length > 0", timeout=30000)
    page.wait_for_timeout(300)


def goto_shop(page, base):
    page.goto(base + '/web/#/shop', wait_until='load', timeout=60000)
    wait_app(page)
    page.wait_for_selector('[data-shop-products]', timeout=20000)


def open_admin(page):
    if page.locator('[data-shop-admin]').count() == 0:
        page.locator('[data-shop-admin-open]').click()
    page.wait_for_selector('[data-shop-admin-categories]', timeout=20000)
    page.wait_for_timeout(200)


def open_category(page, key):
    row = page.locator(f'[data-shop-admin-product="{key}"]')
    row.click()
    page.wait_for_selector('[data-shop-admin-editor]', timeout=10000)
    page.wait_for_timeout(180)
    return page.locator('[data-shop-admin-editor]')


def save_editor(page):
    page.locator('[data-shop-admin-save]').click()
    page.wait_for_selector('[data-shop-admin-editor]', state='detached',
                           timeout=20000)
    page.wait_for_timeout(300)


def close_editor(page):
    if page.locator('[data-shop-admin-editor]').count() == 0:
        return
    page.locator('.shop-editor-foot [data-shop-admin-cancel]').click()
    if page.locator('[data-shop-admin-leave-discard]').count():
        page.locator('[data-shop-admin-leave-discard]').click()
    page.wait_for_selector('[data-shop-admin-editor]', state='detached',
                           timeout=5000)
    page.wait_for_timeout(120)


def screenshot(page, name, *, element=None):
    path = EVIDENCE / 'png' / name
    if element is not None:
        element.screenshot(path=str(path))
    else:
        page.screenshot(path=str(path), full_page=False)
    rel = str(path.relative_to(EVIDENCE))
    if rel not in SHOTS:
        SHOTS.append(rel)
    return rel


def moderation_config(values):
    keys = sorted(k for k in values if (
        k.startswith('shop.products.moderation.') and
        not k.endswith('.payment_mode')) or (
        k.startswith('shop.moderation.actions.')))
    return {k: values.get(k) for k in keys}


def overview_product(base, meta, key, chat_id=None):
    st, data = api(base, meta, 'GET', '/api/shop/admin/overview',
                   chat_id=chat_id)
    if st != 200:
        return None
    for row in data.get('products') or []:
        if row.get('key') == key:
            return row
    return None


def scenario_a(browser):
    print('--- Scenario A ---', flush=True)
    root = BASE_TMP / 'a'
    if root.exists():
        shutil.rmtree(root)
    stand = Stand(root, 48131)
    stand.start()
    try:
        meta = stand.meta
        chat = meta['chats'][0]['chat_id']
        ctx, page, errs = open_ctx(browser, meta, owner=True, global_scope=True)
        goto_shop(page, stand.base)
        open_admin(page)
        ed = open_category(page, 'moderation')
        panel = ed.locator('.shop-editor-panel').bounding_box()
        check('a.one_click_geometry_1440',
              abs(panel['x'] - 340) <= 2 and abs(panel['y'] - 40) <= 2
              and abs(panel['width'] - 760) <= 2
              and abs(panel['height'] - 820) <= 2, panel)
        ed.locator('[data-shop-admin-payment-mode-option="paid"]').click()
        for sel in ed.locator('[data-shop-admin-long-mode]').all():
            sel.select_option('free')
        for row in ed.locator('[data-shop-admin-one-shot]').all():
            key = row.get_attribute('data-shop-admin-one-shot')
            cb = row.locator('[data-shop-admin-one-shot-enabled]')
            if not cb.is_checked():
                cb.check()
            inp = row.locator('[data-shop-admin-one-shot-price]')
            for value in ('', '0', '', '0'):
                inp.fill(value)
                page.wait_for_timeout(35)
                red = ed.locator(
                    f'[data-shop-admin-one-shot-error="{key}"]').count()
                live = ed.locator(
                    f'[data-shop-admin-one-shot-live-error="{key}"]').count()
                check(f'a.one_shot.{key}.{value or "empty"}.no_red',
                      red == 0 and live == 0, (red, live))
        while ed.locator('[data-shop-admin-tier-remove]').count():
            ed.locator('[data-shop-admin-tier-remove]').first.click()
        check('a.no_tariffs_empty_state',
              ed.locator('[data-shop-admin-tiers-empty]').is_visible())
        check('a.no_field_errors',
              ed.locator('.shop-field__error').count() == 0,
              ed.locator('.shop-field__error').all_inner_texts())
        check('a.save_ready_not_blocked',
              ed.locator('[data-shop-admin-save]').is_enabled())
        screenshot(page, 'scenario-a-moderation-paid-free-desktop.png')
        save_editor(page)
        notice = page.locator('[data-shop-admin-notice]').inner_text()
        check('a.save_notice', 'Настройки сохранены' in notice, notice)
        ed = open_category(page, 'moderation')
        modes = ed.locator('[data-shop-admin-long-mode]')
        mode_vals = [modes.nth(i).input_value()
                     for i in range(modes.count())]
        check('a.reopen_long_free', all(v == 'free' for v in mode_vals),
              mode_vals)
        ones = ed.locator('[data-shop-admin-one-shot-price]')
        one_vals = [ones.nth(i).input_value()
                    for i in range(ones.count())]
        check('a.reopen_one_shot_zero',
              all(v == '0' for v in one_vals), one_vals)
        check('a.reopen_no_tariffs',
              ed.locator('[data-shop-admin-tier-remove]').count() == 0
              and ed.locator('[data-shop-admin-tiers-empty]').is_visible())
        check('a.reopen_no_errors',
              ed.locator('.shop-field__error').count() == 0)
        screenshot(page, 'scenario-a-moderation-reopened.png')
        close_editor(page)

        mod = overview_product(stand.base, meta, 'moderation')
        check('a.server_no_tiers',
              mod and len(mod['moderation']['shared_tiers']) == 0,
              mod and mod['moderation']['shared_tiers'])
        long_rows = mod['moderation']['long_actions']
        one_rows = mod['moderation']['one_shot_actions']
        check('a.server_long_free',
              all(r['pricing_mode'] == 'free' for r in long_rows),
              [(r['key'], r['pricing_mode']) for r in long_rows])
        check('a.server_one_shot_zero',
              all(r['price_xtr'] == 0 for r in one_rows),
              [(r['key'], r['price_xtr']) for r in one_rows])
        check('a.owner_page_no_errors', not errs, errs)
        ctx.close()

        # Ordinary participant: storefront + free kick and long action flows.
        bctx, bpage, berrs = open_ctx(browser, meta, owner=False, chat_id=chat)
        goto_shop(bpage, stand.base)
        card = bpage.locator('[data-shop-product="moderation"]')
        card_text = card.inner_text()
        check('a.member_card_free',
              'Бесплатно' in card_text and '★' not in card_text,
              card_text[:400])
        screenshot(bpage, 'scenario-a-member-storefront.png')

        st, _ = api(stand.base, meta, 'POST', '/__stand__/intent_payload',
                    owner=False, body={
                        'capability': 'kick', 'duration_seconds': None,
                        'target_mention': 'u5006', 'needs_clarification': False})
        check('a.intent_kick_stub', st == 200, st)
        card.click()
        bpage.wait_for_selector('[data-shop-checkout]', timeout=10000)
        bpage.locator('[data-shop-moderation-text]').fill('кикни @u5006')
        bpage.locator('[data-shop-confirm]').click()
        bpage.wait_for_selector('[data-shop-intake-preview]', timeout=20000)
        bpage.wait_for_timeout(200)
        preview = bpage.locator('[data-shop-checkout]').inner_text()
        check('a.member_kick_preview_free',
              'Бесплатно' in preview and 'Кикнуть' in preview
              and '★' not in preview, preview[:600])
        bpage.locator('[data-shop-confirm]').click()
        bpage.wait_for_function(
            "() => !document.querySelector('[data-shop-checkout]')",
            timeout=20000)
        bpage.wait_for_timeout(400)
        st, orders = api(stand.base, meta, 'GET', '/api/shop/orders',
                         owner=False, chat_id=chat)
        order_list = (orders.get('orders') if isinstance(orders, dict)
                      else orders) or []
        mod_orders = [o for o in order_list
                      if o.get('product_key') == 'moderation']
        kick_order = mod_orders[0] if mod_orders else None
        check('a.member_kick_order_zero',
              st == 200 and kick_order is not None
              and (kick_order.get('amount_xtr') in (0, None)
                   or kick_order.get('amount_label') == 'Бесплатно'),
              kick_order)

        st, _ = api(stand.base, meta, 'POST', '/__stand__/intent_payload',
                    owner=False, body={
                        'capability': 'mute', 'duration_seconds': 900,
                        'target_mention': 'u5006', 'needs_clarification': False})
        check('a.intent_mute_stub', st == 200, st)
        bpage.locator('[data-shop-tab="store"]').click()
        bpage.wait_for_selector('[data-shop-product="moderation"]',
                                timeout=10000)
        bpage.locator('[data-shop-product="moderation"]').click()
        bpage.wait_for_selector('[data-shop-checkout]', timeout=10000)
        bpage.locator('[data-shop-moderation-text]').fill(
            'замути @u5006 на 15 минут')
        bpage.locator('[data-shop-confirm]').click()
        bpage.wait_for_selector('[data-shop-intake-preview]', timeout=20000)
        bpage.wait_for_timeout(200)
        preview2 = bpage.locator('[data-shop-checkout]').inner_text()
        check('a.member_long_preview_free',
              'Бесплатно' in preview2 and '15 минут' in preview2
              and '★' not in preview2, preview2[:600])
        bpage.locator('[data-shop-confirm]').click()
        bpage.wait_for_function(
            "() => !document.querySelector('[data-shop-checkout]')",
            timeout=20000)
        bpage.wait_for_timeout(400)
        st, orders2 = api(stand.base, meta, 'GET', '/api/shop/orders',
                          owner=False, chat_id=chat)
        order_list2 = (orders2.get('orders') if isinstance(orders2, dict)
                       else orders2) or []
        mod2 = [o for o in order_list2
                if o.get('product_key') == 'moderation']
        long_order = mod2[0] if mod2 else None
        check('a.member_long_order_15m_free',
              st == 200 and long_order is not None
              and long_order.get('duration_seconds') == 900
              and (long_order.get('amount_xtr') in (0, None)
                   or long_order.get('amount_label') == 'Бесплатно'),
              long_order)
        check('a.member_page_no_errors', not berrs, berrs)
        bctx.close()
        CAPTURED['scenario_a'] = {
            'moderation': mod,
            'kick_order': kick_order,
            'long_order': long_order,
        }
    finally:
        stand.stop()


def create_b_config(page, meta):
    ed = open_category(page, 'moderation')
    while ed.locator('[data-shop-admin-tier-remove]').count():
        ed.locator('[data-shop-admin-tier-remove]').first.click()
    specs = [
        ('Час', '1', 'hours', '11'),
        ('3 часа', '3', 'hours', '22'),
        ('День', '1', 'days', '333'),
        ('Бессрочно', None, None, '444'),
    ]
    for name, dur, unit, price in specs:
        ed.locator('[data-shop-admin-tier-add]').click()
        row = ed.locator('[data-shop-tier-row]').last
        row.locator('[data-shop-tier-name]').fill(name)
        if dur is None:
            row.locator('[data-shop-tier-duration-mode]').select_option(
                'indefinite')
        else:
            row.locator('[data-shop-tier-duration-mode]').select_option(
                'finite')
            row.locator('[data-shop-tier-duration]').fill(dur)
            row.locator('[data-shop-tier-duration-unit]').select_option(unit)
        row.locator('[data-shop-tier-price]').fill(price)
    rows = ed.locator('[data-shop-tier-row]')
    rows.nth(1).locator('[data-shop-admin-tier-enabled]').uncheck()
    ed.locator('[data-shop-admin-tier-up]').nth(3).click()
    for key, value in (('kick', '7'), ('unban', '0'), ('unmute', '5'),
                       ('delete_message', '3'), ('media_allow', '4')):
        ed.locator(
            f'[data-shop-admin-one-shot-price="{key}"]').fill(value)
        cb = ed.locator(
            f'[data-shop-admin-one-shot-enabled="{key}"]')
        if not cb.is_checked():
            cb.check()
    ed.locator('[data-shop-admin-long-mode="mute"]').select_option('free_upto')
    ed.locator('[data-shop-admin-free-upto="mute"] input').fill('2')
    ed.locator('[data-shop-admin-free-upto="mute"] select').select_option(
        'hours')
    ed.locator('[data-shop-admin-long-mode="temp_ban"]').select_option('tiers')
    ed.locator('[data-shop-admin-long-mode="media_restrict"]').select_option(
        'disabled')
    ed.locator('[data-shop-admin-long-mode="delete_new_messages"]').select_option(
        'free')
    return ed


def scenario_b(browser):
    print('--- Scenario B ---', flush=True)
    root1 = BASE_TMP / 'b1'
    root2 = BASE_TMP / 'b2'
    for root in (root1, root2):
        if root.exists():
            shutil.rmtree(root)
    stand = Stand(root1, 48132)
    stand.start()
    try:
        meta = stand.meta
        chats = meta['chats']
        chat_a = chats[0]['chat_id']
        chat_b = chats[1]['chat_id']
        ctx, page, errs = open_ctx(browser, meta, owner=True,
                                   global_scope=True)
        goto_shop(page, stand.base)
        open_admin(page)
        ed = create_b_config(page, meta)
        save_editor(page)
        paid_values = moderation_config(stand.values())
        check('b.created_snapshot',
              len(paid_values.get('shop.products.moderation.tiers') or []) == 4,
              paid_values.get('shop.products.moderation.tiers'))
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        ed = open_category(page, 'moderation')
        reopened = moderation_config(stand.values())
        check('b.reload_config_stable', reopened == paid_values)
        # switch to free
        ed.locator('[data-shop-admin-payment-mode-option="free"]').click()
        save_editor(page)
        free_state = moderation_config(stand.values())
        check('b.free_toggle_preserves_config',
              free_state == paid_values
              and stand.values().get(
                  'shop.products.moderation.payment_mode') == 'free',
              {'free': free_state, 'paid': paid_values})
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        ed = open_category(page, 'moderation')
        check('b.free_mode_persisted_reload',
              ed.locator(
                  '[data-shop-admin-payment-mode-option="free"]'
              ).get_attribute('aria-checked') == 'true')
        caption = ed.locator('[data-shop-admin-saved-tariffs-caption]')
        check('b.free_caption_visible',
              caption.is_visible()
              and 'Тарифы сохранены и временно не применяются.' in
              caption.inner_text(), caption.all_inner_texts())
        details = ed.locator('[data-shop-admin-saved-tariffs]')
        check('b.free_details_collapsed', details.get_attribute('open') is None)
        check('b.free_summary_name',
              'Сохраненные тарифы и цены' in
              ed.locator('[data-shop-admin-tariffs-summary]').inner_text())
        details.locator('summary').click()
        page.wait_for_timeout(150)
        free_prices = [ed.locator('[data-shop-tier-price]').nth(i).input_value()
                       for i in range(ed.locator('[data-shop-tier-price]').count())]
        check('b.free_saved_prices_real',
              free_prices == ['11', '22', '444', '333'], free_prices)
        screenshot(page, 'scenario-b-free-saved-tariffs-desktop.png')
        # edit saved tariff in free mode and save; then restore original
        ed.locator('[data-shop-tier-price]').first.fill('111')
        save_editor(page)
        edited = moderation_config(stand.values())
        check('b.free_edit_saved_tariff_persisted',
              edited['shop.products.moderation.tiers'][0]['price_xtr'] == 111
              and stand.values().get(
                  'shop.products.moderation.payment_mode') == 'free'
              and {k: v for k, v in edited.items()
                   if k != 'shop.products.moderation.tiers'}
              == {k: v for k, v in paid_values.items()
                  if k != 'shop.products.moderation.tiers'},
              edited['shop.products.moderation.tiers'][0])
        ed = open_category(page, 'moderation')
        ed.locator('[data-shop-admin-saved-tariffs] summary').click()
        page.wait_for_timeout(120)
        ed.locator('[data-shop-tier-price]').first.fill('11')
        save_editor(page)
        # restart the test application instance with persisted config store
        stand.stop()
        root2.mkdir(parents=True, exist_ok=True)
        shutil.copy(root1 / 'settings_state.json',
                    root2 / 'settings_state.json')
        stand = Stand(root2, 48132)
        stand.start()
        meta = stand.meta
        ctx.close()
        ctx, page, errs = open_ctx(browser, meta, owner=True,
                                   global_scope=True)
        goto_shop(page, stand.base)
        open_admin(page)
        ed = open_category(page, 'moderation')
        check('b.restart_free_persisted',
              ed.locator(
                  '[data-shop-admin-payment-mode-option="free"]'
              ).get_attribute('aria-checked') == 'true'
              and stand.values().get(
                  'shop.products.moderation.payment_mode') == 'free')
        ed.locator('[data-shop-admin-saved-tariffs] summary').click()
        page.wait_for_timeout(120)
        restart_prices = [
            ed.locator('[data-shop-tier-price]').nth(i).input_value()
            for i in range(ed.locator('[data-shop-tier-price]').count())]
        check('b.restart_saved_values',
              restart_prices == ['11', '22', '444', '333']
              and moderation_config(stand.values()) == paid_values,
              {'prices': restart_prices,
               'state': moderation_config(stand.values())})
        # return to paid and compare exact snapshot
        ed.locator('[data-shop-admin-payment-mode-option="paid"]').click()
        save_editor(page)
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        ed = open_category(page, 'moderation')
        check('b.paid_return_mode',
              ed.locator(
                  '[data-shop-admin-payment-mode-option="paid"]'
              ).get_attribute('aria-checked') == 'true')
        check('b.paid_return_exact_snapshot',
              moderation_config(stand.values()) == paid_values)
        close_editor(page)

        # Global shop free mode preserves every service's saved config too.
        def config_without_modes():
            return {k: v for k, v in stand.values().items()
                    if k != 'shop.payment_mode'
                    and not k.endswith('.payment_mode')}
        global_before = config_without_modes()
        page.locator('[data-shop-global-payment-option="free"]').click()
        page.wait_for_function(
            "() => { var el = document.querySelector('[data-shop-global-payment-state]');"
            " return el && el.innerText.indexOf("
            "'Все включенные услуги бесплатны.') >= 0; }", timeout=15000)
        wait_state(stand.base, lambda s: (
            s.get('values', {}).get('shop.payment_mode') == 'free'))
        global_note = page.locator('[data-shop-global-payment-state]').inner_text()
        check('b.global_free_caption',
              'Все включенные услуги бесплатны. Сохраненные цены и тарифы не изменяются.'
              in global_note, global_note)
        check('b.global_free_preserves',
              moderation_config(stand.values()) == paid_values
              and config_without_modes() == global_before,
              {'moderation_changed': moderation_config(stand.values()) != paid_values,
               'keys': sorted(set(config_without_modes()) ^ set(global_before))})
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        check('b.global_free_reload',
              stand.values().get('shop.payment_mode') == 'free')
        page.locator('[data-shop-global-payment-option="services"]').click()
        page.wait_for_function(
            "() => { var el = document.querySelector('[data-shop-global-payment-state]');"
            " return el && el.innerText.indexOf("
            "'Цены и тарифы каждой услуги') >= 0; }", timeout=15000)
        wait_state(stand.base, lambda s: (
            s.get('values', {}).get('shop.payment_mode') == 'services'))
        check('b.global_services_restores',
              moderation_config(stand.values()) == paid_values
              and config_without_modes() == global_before,
              {'moderation_changed': moderation_config(stand.values()) != paid_values,
               'keys': sorted(set(config_without_modes()) ^ set(global_before))})

        # Chat scope override/free + inheritance, second chat independent.
        chat_ctx, chat_page, chat_errs = open_ctx(
            browser, meta, owner=True, chat_id=chat_a)
        goto_shop(chat_page, stand.base)
        open_admin(chat_page)
        ed = open_category(chat_page, 'moderation')
        check('b.chat_scope_conversation',
              str(chat_page.evaluate("() => window.__adminbotVm.activeChatId")) == str(chat_a)
              and str(chat_page.evaluate("() => window.__adminbotVm.shopAdminDraft.chatId")) == str(chat_a),
              [chat_page.evaluate("() => window.__adminbotVm.activeChatId"),
               chat_page.evaluate("() => window.__adminbotVm.shopAdminDraft.chatId"),
               chat_a])
        ed.locator('[data-shop-admin-payment-mode-option="free"]').click()
        save_editor(chat_page)
        mod_a = overview_product(stand.base, meta, 'moderation', chat_id=chat_a)
        mod_b = overview_product(stand.base, meta, 'moderation', chat_id=chat_b)
        check('b.chat_a_free_own',
              mod_a and mod_a.get('payment_mode') == 'free'
              and mod_a.get('payment_override') == 'free', mod_a)
        check('b.chat_b_unaffected',
              mod_b and mod_b.get('payment_mode') == 'paid'
              and mod_b.get('payment_override') == 'inherit', mod_b)
        ed = open_category(chat_page, 'moderation')
        ed.locator('[data-shop-admin-payment-mode-option="inherit"]').click()
        save_editor(chat_page)
        mod_a2 = overview_product(stand.base, meta, 'moderation', chat_id=chat_a)
        check('b.chat_a_inherit_restored',
              mod_a2 and mod_a2.get('payment_mode') == 'paid'
              and mod_a2.get('payment_override') == 'inherit', mod_a2)
        chat_ctx.close()

        # Other four categories: mode toggle preserves stored config.
        def service_keys(prefixes):
            vals = stand.values()
            return {k: v for k, v in vals.items()
                    if any(k.startswith(p) for p in prefixes)
                    and not k.endswith('.payment_mode')}
        service_groups = {
            'personality': ('shop.products.personality.',
                            'shop.products.personality_vote.'),
            'task': ('shop.products.task.',),
            'avatar': ('shop.products.avatar.',),
            'image_generation': ('shop.products.image_generation.',
                                 'billing.image_', 'limits.image_'),
        }
        other_results = {}
        for key, prefixes in service_groups.items():
            before = service_keys(prefixes)
            ed = open_category(page, key)
            ed.locator('[data-shop-admin-payment-mode-option="free"]').click()
            save_editor(page)
            during = service_keys(prefixes)
            ed = open_category(page, key)
            ed.locator('[data-shop-admin-payment-mode-option="paid"]').click()
            save_editor(page)
            after = service_keys(prefixes)
            ok = before == during == after
            other_results[key] = ok
            check(f'b.service_mode_preserves.{key}', ok,
                  {'before': before, 'during': during, 'after': after})
        CAPTURED['scenario_b'] = {
            'paid_snapshot': paid_values,
            'restart_prices': restart_prices,
            'other_services': other_results,
            'chat_a': mod_a2,
            'chat_b': mod_b,
        }
        check('b.page_no_errors', not errs and not chat_errs,
              [errs, chat_errs])
        ctx.close()
    finally:
        stand.stop()


def scenario_c(browser):
    print('--- Scenario C ---', flush=True)
    root = BASE_TMP / 'c'
    if root.exists():
        shutil.rmtree(root)
    stand = Stand(root, 48133)
    stand.start()
    try:
        meta = stand.meta
        chat_a = meta['chats'][0]['chat_id']
        ctx, page, errs = open_ctx(browser, meta, owner=True, chat_id=chat_a)
        goto_shop(page, stand.base)
        open_admin(page)
        ed = open_category(page, 'moderation')
        check('c.allow_checkbox_visible',
              ed.locator('[data-shop-admin-allow-admin-moderation]').count() == 1)
        check('c.priority_checkbox_visible',
              ed.locator('[data-shop-admin-authority-priority]').count() == 1)
        perm_text = ed.locator('[data-shop-admin-permissions]').inner_text()
        check('c.exact_labels',
              'Разрешить модерацию администраторов' in perm_text
              and 'Если выключено, администраторов нельзя модерировать через бота.'
              in perm_text
              and 'Приоритет решений бота над ручной модерацией' in perm_text
              and 'Восстанавливать действующие ограничения после ручного'
              in perm_text, perm_text)
        combos = [(True, True), (True, False), (False, True), (False, False)]
        saved_combos = []
        for allow, prio in combos:
            a = ed.locator('[data-shop-admin-allow-admin-moderation]')
            p = ed.locator('[data-shop-admin-authority-priority]')
            if a.is_checked() != allow:
                a.click()
            if p.is_checked() != prio:
                p.click()
            draft_flags = page.evaluate(
                "() => {var d=window.__adminbotVm.shopAdminDraft; "
                "return [d.allowAdminModeration, d.authorityPriority];}")
            check(f'c.combo_draft.{allow}.{prio}',
                  draft_flags == [allow, prio], draft_flags)
            save_editor(page)
            row = overview_product(stand.base, meta, 'moderation',
                                   chat_id=chat_a)
            got = [row['moderation']['allow_admin_moderation'],
                   row['moderation']['authority_priority']]
            check(f'c.combo_server.{allow}.{prio}', got == [allow, prio], got)
            ed = open_category(page, 'moderation')
            got_ui = [ed.locator(
                '[data-shop-admin-allow-admin-moderation]').is_checked(),
                ed.locator('[data-shop-admin-authority-priority]').is_checked()]
            check(f'c.combo_reopen.{allow}.{prio}', got_ui == [allow, prio],
                  got_ui)
            saved_combos.append(got)
        screenshot(page, 'scenario-c-permissions-chat.png')
        close_editor(page)
        # Global scope explicitly explains local-only policy and offers a path.
        gctx, gpage, gerrs = open_ctx(browser, meta, owner=True,
                                      global_scope=True)
        goto_shop(gpage, stand.base)
        open_admin(gpage)
        ged = open_category(gpage, 'moderation')
        check('c.global_local_only_notice',
              'Настраивается отдельно для каждого чата.' in
              ged.locator('[data-shop-admin-admin-moderation-global]').inner_text())
        check('c.global_has_chat_picker',
              ged.locator('[data-shop-admin-permission-chat]').count() == 1
              and ged.locator('[data-shop-admin-open-chat-permissions]').count() == 1)
        screenshot(gpage, 'scenario-c-permissions-global.png')
        gp = ged.locator('[data-shop-admin-authority-priority]')
        check('c.global_priority_initially_on', gp.is_checked())
        if gp.is_checked():
            gp.click()
        save_editor(gpage)
        glob_off = overview_product(stand.base, meta, 'moderation')
        check('c.global_priority_saved_off',
              glob_off and glob_off['moderation']['authority_priority'] is False,
              glob_off and glob_off['moderation'].get('authority_priority'))
        ged = open_category(gpage, 'moderation')
        gp = ged.locator('[data-shop-admin-authority-priority]')
        check('c.global_priority_reopen_off', not gp.is_checked())
        gp.click()
        save_editor(gpage)
        glob_on = overview_product(stand.base, meta, 'moderation')
        check('c.global_priority_restored_on',
              glob_on and glob_on['moderation']['authority_priority'] is True,
              glob_on and glob_on['moderation'].get('authority_priority'))
        gctx.close()
        check('c.page_no_errors', not errs and not gerrs, [errs, gerrs])
        CAPTURED['scenario_c'] = {'combos': saved_combos}
        ctx.close()
    finally:
        stand.stop()


def scenario_d(browser):
    print('--- Scenario D ---', flush=True)
    root = BASE_TMP / 'd'
    if root.exists():
        shutil.rmtree(root)
    stand = Stand(root, 48134)
    stand.start()
    try:
        meta = stand.meta
        chat_a = meta['chats'][0]['chat_id']
        ctx, page, errs = open_ctx(browser, meta, owner=True,
                                   global_scope=True)
        goto_shop(page, stand.base)
        open_admin(page)
        ed = open_category(page, 'moderation')
        # One-shot price contract
        inp = ed.locator('[data-shop-admin-one-shot-price="kick"]')
        for value, expected in (
                ('-1', 'Цена не может быть отрицательной.'),
                ('1.5', 'Укажите целое число Stars.'),
                ('1,5', 'Укажите целое число Stars.'),
                ('abc', 'Укажите целое число Stars.'),
                ('NaN', 'Укажите целое число Stars.'),
                ('Infinity', 'Укажите целое число Stars.'),
                ('1e3', 'Укажите целое число Stars.'),
                ('10000001', 'Цена не может быть больше 10 000 000 Stars.')):
            inp.fill(value)
            page.wait_for_timeout(40)
            err_text = ed.locator(
                '[data-shop-admin-one-shot-live-error="kick"]').inner_text()
            check(f'd.price_error.{value}', err_text == expected, err_text)
        inp.fill('0')
        page.wait_for_timeout(40)
        check('d.price_error_clears_on_zero',
              ed.locator(
                  '[data-shop-admin-one-shot-live-error="kick"]').count() == 0)
        inp.fill('')
        page.wait_for_timeout(40)
        check('d.empty_price_valid',
              ed.locator(
                  '[data-shop-admin-one-shot-live-error="kick"]').count() == 0)
        inp.fill('10000000')
        page.wait_for_timeout(40)
        check('d.max_price_allowed',
              ed.locator(
                  '[data-shop-admin-one-shot-live-error="kick"]').count() == 0)
        inp.fill('')
        page.wait_for_timeout(40)
        # Tier price live error
        ed.locator('[data-shop-tier-price]').first.fill('1.5')
        page.wait_for_timeout(40)
        tier_err = ed.locator('[data-shop-tier-price-live-error]').inner_text()
        check('d.tier_price_error', tier_err == 'Укажите целое число Stars.',
              tier_err)
        ed.locator('[data-shop-tier-price]').first.fill('0')
        page.wait_for_timeout(40)
        check('d.tier_price_error_clears',
              ed.locator('[data-shop-tier-price-live-error]').count() == 0)
        close_editor(page)
        # Fixed price contract on another editor (Поручения)
        ed = open_category(page, 'task')
        price = ed.locator('[data-shop-admin-price]')
        for value, expected in (
                ('-1', 'Цена не может быть отрицательной.'),
                ('1.5', 'Укажите целое число Stars.'),
                ('abc', 'Укажите целое число Stars.')):
            price.fill(value)
            page.wait_for_timeout(40)
            got = ed.locator('[data-shop-admin-price-error]').inner_text()
            check(f'd.task_price_error.{value}', got == expected, got)
        price.fill('0')
        page.wait_for_timeout(40)
        check('d.task_price_error_clears',
              ed.locator('[data-shop-admin-price-error]').count() == 0)
        close_editor(page)

        # Slow/error request + chat switch: skeleton, error and retry.
        ed = open_category(page, 'moderation')
        check('d.global_chat_path_exists',
              ed.locator('[data-shop-admin-permission-chat]').count() == 1
              and ed.locator('[data-shop-admin-open-chat-permissions]').count() == 1)

        def delay_overview(route):
            time.sleep(0.8)
            route.continue_()
        page.route('**/api/shop/admin/overview**', delay_overview)
        ed.locator('[data-shop-admin-permission-chat]').select_option(
            str(chat_a))
        start_info = page.evaluate("""async () => {
          const t0 = performance.now();
          const btn = document.querySelector(
            '[data-shop-admin-open-chat-permissions]');
          btn.click();
          await new Promise((resolve) => {
            if (document.querySelector('[data-shop-admin-skeleton]')) {
              resolve(); return;
            }
            const obs = new MutationObserver(() => {
              if (document.querySelector('[data-shop-admin-skeleton]')) {
                obs.disconnect(); resolve();
              }
            });
            obs.observe(document.body, {childList: true, subtree: true});
            setTimeout(() => { obs.disconnect(); resolve(); }, 1200);
          });
          return {
            elapsed_ms: performance.now() - t0,
            skeleton: !!document.querySelector('[data-shop-admin-skeleton]'),
            modal: !!document.querySelector('[data-shop-admin-editor]'),
          };
        }""")
        check('d.open_skeleton_immediately',
              start_info['elapsed_ms'] < 1000
              and start_info['skeleton'] and start_info['modal'],
              start_info)
        page.wait_for_selector('[data-shop-admin-allow-admin-moderation]',
                               timeout=10000)
        page.wait_for_timeout(200)
        check('d.slow_loaded_chat_editor',
              page.locator('.shop-modal__title').inner_text() == 'Модерация'
              and page.locator('[data-shop-admin-allow-admin-moderation]').count() == 1)
        page.unroute('**/api/shop/admin/overview**', delay_overview)
        close_editor(page)

        # Error request -> modal stays open, message + retry.
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        ed = open_category(page, 'moderation')
        err_route = lambda route: route.fulfill(
            status=503, content_type='application/json',
            body=json.dumps({'detail': 'fail'}))
        page.route('**/api/shop/admin/overview**', err_route)
        ed.locator('[data-shop-admin-permission-chat]').select_option(
            str(chat_a))
        ed.locator('[data-shop-admin-open-chat-permissions]').click()
        page.wait_for_selector('[data-shop-admin-load-error]', timeout=10000)
        check('d.load_error_exact',
              page.locator('[data-shop-admin-load-error]').inner_text()
              == 'Не удалось загрузить настройки.')
        check('d.load_error_keeps_modal_and_retry',
              page.locator('[data-shop-admin-editor]').is_visible()
              and page.locator('[data-shop-admin-retry]').is_visible()
              and not page.locator('[data-shop-admin-save]').is_enabled())
        page.unroute('**/api/shop/admin/overview**', err_route)
        page.locator('[data-shop-admin-retry]').click()
        page.wait_for_selector('[data-shop-admin-allow-admin-moderation]',
                               timeout=10000)
        check('d.retry_loads_form',
              page.locator('[data-shop-admin-load-error]').count() == 0
              and page.locator('[data-shop-admin-save]').is_enabled())
        close_editor(page)

        # Save network error keeps draft; retry works.
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        ed = open_category(page, 'moderation')
        inp = ed.locator('[data-shop-admin-one-shot-price="kick"]')
        inp.fill('123')
        page.wait_for_timeout(50)
        fail_route = lambda route: route.fulfill(
            status=503, content_type='application/json',
            body=json.dumps({'detail': 'fail'}))
        page.route('**/api/shop/admin/catalog/moderation', fail_route)
        ed.locator('[data-shop-admin-save]').click()
        page.wait_for_selector('[data-shop-admin-error]', timeout=10000)
        check('d.save_error_keeps_draft',
              page.locator('[data-shop-admin-editor]').is_visible()
              and inp.input_value() == '123'
              and page.locator('[data-shop-admin-error]').inner_text() != '')
        page.unroute('**/api/shop/admin/catalog/moderation', fail_route)
        ed.locator('[data-shop-admin-save]').click()
        page.wait_for_selector('[data-shop-admin-editor]', state='detached',
                               timeout=20000)
        page.wait_for_timeout(300)
        ed = open_category(page, 'moderation')
        check('d.save_retry_persists',
              ed.locator(
                  '[data-shop-admin-one-shot-price="kick"]'
              ).input_value() == '123')
        close_editor(page)

        # Rapid double-save sends one request.
        ed = open_category(page, 'moderation')
        inp = ed.locator('[data-shop-admin-one-shot-price="kick"]')
        inp.fill('124')
        page.wait_for_timeout(40)
        post_count = {'n': 0}
        def slow_post(route):
            post_count['n'] += 1
            time.sleep(0.3)
            route.continue_()
        page.route('**/api/shop/admin/catalog/moderation', slow_post)
        page.evaluate(
            "() => { const b=document.querySelector('[data-shop-admin-save]'); "
            "b.click(); b.click(); }")
        page.wait_for_selector('[data-shop-admin-editor]', state='detached',
                               timeout=20000)
        page.wait_for_timeout(400)
        page.unroute('**/api/shop/admin/catalog/moderation', slow_post)
        check('d.double_click_single_request', post_count['n'] == 1,
              post_count)
        close_editor(page)

        # Responsive geometry and screenshots.
        sizes = [(1440, 900), (768, 1024), (390, 844), (320, 640)]
        responsive = {}
        for width, height in sizes:
            rctx, rpage, rerrs = open_ctx(
                browser, meta, owner=True, global_scope=True,
                width=width, height=height)
            try:
                goto_shop(rpage, stand.base)
                open_admin(rpage)
                red = open_category(rpage, 'moderation')
                panel = red.locator('.shop-editor-panel').bounding_box()
                head = red.locator('.shop-editor-head').bounding_box()
                foot = red.locator('.shop-editor-foot').bounding_box()
                save = red.locator('[data-shop-admin-save]').bounding_box()
                cancel = red.locator('[data-shop-admin-cancel]').bounding_box()
                overflow = rpage.evaluate(
                    "() => document.documentElement.scrollWidth - "
                    "document.documentElement.clientWidth")
                ok = (overflow <= 1
                      and panel['x'] >= -1 and panel['y'] >= -1
                      and panel['x'] + panel['width'] <= width + 1
                      and panel['y'] + panel['height'] <= height + 1
                      and head['y'] >= panel['y'] - 1
                      and foot['y'] + foot['height'] <= panel['y'] + panel['height'] + 1
                      and save['height'] >= (44 if width <= 600 else 39)
                      and cancel['height'] >= (44 if width <= 600 else 39))
                if width <= 600:
                    ok = ok and abs(save['width'] - cancel['width']) <= 2
                responsive[f'{width}x{height}'] = {
                    'panel': panel, 'head': head, 'foot': foot,
                    'save': save, 'cancel': cancel, 'overflow': overflow,
                    'ok': ok}
                check(f'd.responsive.{width}x{height}', ok,
                      responsive[f'{width}x{height}'])
                if width in (1440, 768, 390, 320):
                    screenshot(rpage, f'scenario-d-moderation-{width}x{height}.png')
                check(f'd.responsive.{width}x{height}.no_errors',
                      not rerrs, rerrs)
                rctx.close()
            except Exception as exc:
                check(f'd.responsive.{width}x{height}', False, repr(exc))
                rctx.close()
        # Other shared editor (Генерации) opens and follows common layout.
        ed = open_category(page, 'image_generation')
        text = ed.inner_text()
        check('d.other_editor_generations',
              'Генерации' in text and 'Бесплатные генерации' in text
              and 'Пакеты генераций' in text and 'Цена пакета, ★' in text)
        close_editor(page)
        screenshot(page, 'scenario-d-generations-editor-1440.png')
        CAPTURED['scenario_d'] = {
            'responsive': responsive,
            'post_count': post_count,
            'price_errors': True,
        }
        check('d.page_no_errors', not errs, errs)
        ctx.close()
    finally:
        stand.stop()


def main():
    BASE_TMP.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path='/usr/bin/chromium', headless=True,
            args=['--no-sandbox'])
        try:
            scenario_a(browser)
            scenario_b(browser)
            scenario_c(browser)
            scenario_d(browser)
        finally:
            browser.close()
    payload = {
        'checks_total': len(CHECKS),
        'checks_failed': sum(1 for c in CHECKS if not c['ok']),
        'checks': CHECKS,
        'screenshots': SHOTS,
        'captured': CAPTURED,
    }
    (EVIDENCE / 'json' / 'acceptance.json').write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    lines = [('PASS ' if c['ok'] else 'FAIL ') + c['check'] +
             ('' if c['ok'] else ': ' + str(c['detail']))
             for c in CHECKS]
    lines.append(f"TOTAL {payload['checks_total']} FAILED "
                 f"{payload['checks_failed']}")
    (EVIDENCE / 'checks' / 'acceptance.txt').write_text(
        '\n'.join(lines) + '\n', encoding='utf-8')
    print(lines[-1])
    return 0 if payload['checks_failed'] == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
