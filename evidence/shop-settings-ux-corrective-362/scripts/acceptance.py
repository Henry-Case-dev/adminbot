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
    page.wait_for_function(
        "() => { var v = window.__adminbotVm; var d = v && v.shopAdminDraft;"
        " return !!document.querySelector('[data-shop-admin-editor]')"
        " && !!d && !d.loading && !d.loadError; }", timeout=10000)
    page.wait_for_timeout(120)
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


def full_stand_state(stand):
    st = stand.state()
    values = dict(st.get('values') or {})
    chats = {
        str(cid): dict((prof or {}).get('overrides') or {})
        for cid, prof in (st.get('chat_profiles') or {}).items()
    }
    return {'values': values, 'chat_overrides': chats}


def dict_diff(before, after):
    out = {}
    for key in sorted(set(before) | set(after)):
        if key not in before or key not in after or before.get(key) != after.get(key):
            out[key] = {'before': before.get(key, '<missing>'),
                        'after': after.get(key, '<missing>')}
    return out


def service_snapshot(stand, prefixes):
    values = stand.values()
    return {k: v for k, v in values.items()
            if any(k.startswith(p) for p in prefixes)}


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
    root = BASE_TMP / 'b'
    if root.exists():
        shutil.rmtree(root)
    stand = Stand(root, 48132)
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
        # Establish an explicit global services mode marker while the
        # whole-shop mode is tested below.
        page.locator('[data-shop-global-payment-option="services"]').click()
        wait_state(stand.base, lambda st: (
            st.get('values', {}).get('shop.payment_mode') == 'services'))
        page.wait_for_function(
            "() => !window.__adminbotVm.shopGlobalPaymentSaving", timeout=15000)
        initial_state = full_stand_state(stand)

        ed = create_b_config(page, meta)
        save_editor(page)
        paid_mod_values = service_snapshot(
            stand, ('shop.products.moderation.', 'shop.moderation.'))
        check('b.created_snapshot',
              len(paid_mod_values.get('shop.products.moderation.tiers') or []) == 4,
              paid_mod_values.get('shop.products.moderation.tiers'))
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        ed = open_category(page, 'moderation')
        reopened = service_snapshot(
            stand, ('shop.products.moderation.', 'shop.moderation.'))
        check('b.reload_config_stable', reopened == paid_mod_values)

        # Toggle service to free: only its payment_mode key changes.
        ed.locator('[data-shop-admin-payment-mode-option="free"]').click()
        save_editor(page)
        free_mod_values = service_snapshot(
            stand, ('shop.products.moderation.', 'shop.moderation.'))
        expected_free_mod = dict(paid_mod_values)
        expected_free_mod['shop.products.moderation.payment_mode'] = 'free'
        check('b.free_toggle_preserves_config_full',
              free_mod_values == expected_free_mod
              and stand.values().get(
                  'shop.products.moderation.payment_mode') == 'free',
              dict_diff(expected_free_mod, free_mod_values))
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
        caption.scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        cbox = caption.bounding_box()
        check('b.free_caption_in_viewport_collapsed',
              cbox and cbox['y'] < 850 and cbox['y'] + cbox['height'] > 0,
              cbox)
        screenshot(page, 'scenario-b-free-tariffs-collapsed.png')
        details.locator('summary').scroll_into_view_if_needed()
        page.wait_for_timeout(100)
        details.locator('summary').click()
        page.wait_for_timeout(150)
        free_prices = [ed.locator('[data-shop-tier-price]').nth(i).input_value()
                       for i in range(ed.locator('[data-shop-tier-price]').count())]
        check('b.free_saved_prices_real',
              free_prices == ['11', '22', '444', '333'], free_prices)
        caption.scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        cbox2 = caption.bounding_box()
        check('b.free_caption_in_viewport_expanded',
              cbox2 and cbox2['y'] < 850 and cbox2['y'] + cbox2['height'] > 0,
              cbox2)
        screenshot(page, 'scenario-b-free-tariffs-expanded.png')
        # Return to the top of the tariff block before editing its first row.
        ed.locator('[data-shop-admin-saved-tariffs] summary').scroll_into_view_if_needed()
        page.wait_for_timeout(100)
        # Edit and save saved tariff in free mode, then restore exact value.
        ed.locator('[data-shop-tier-price]').first.fill('111')
        save_editor(page)
        edited_values = service_snapshot(
            stand, ('shop.products.moderation.', 'shop.moderation.'))
        expected_edited = dict(expected_free_mod)
        expected_edited['shop.products.moderation.tiers'] = list(
            expected_free_mod['shop.products.moderation.tiers'])
        expected_edited['shop.products.moderation.tiers'][0] = dict(
            expected_edited['shop.products.moderation.tiers'][0])
        expected_edited['shop.products.moderation.tiers'][0]['price_xtr'] = 111
        check('b.free_edit_saved_tariff_persisted',
              edited_values == expected_edited,
              dict_diff(expected_edited, edited_values))
        ed = open_category(page, 'moderation')
        ed.locator('[data-shop-admin-saved-tariffs] summary').click()
        page.wait_for_timeout(120)
        ed.locator('[data-shop-tier-price]').first.fill('11')
        save_editor(page)
        restored_mod_values = service_snapshot(
            stand, ('shop.products.moderation.', 'shop.moderation.'))
        check('b.free_edit_restored_exact',
              restored_mod_values == expected_free_mod,
              dict_diff(expected_free_mod, restored_mod_values))

        # Same-root restart preserves free mode, saved tariffs, orders and
        # chat/config snapshots (no settings_state-only copy workaround).
        before_restart_orders = len(stand.state().get('orders') or [])
        old_pid = stand.proc.pid
        stand.stop()
        stand = Stand(root, 48132)
        stand.start()
        meta = stand.meta
        check('b.restart_same_root_new_process',
              stand.proc.pid != old_pid and root.exists(),
              {'old_pid': old_pid, 'new_pid': stand.proc.pid})
        restart_state = full_stand_state(stand)
        check('b.restart_same_root_orders_persist',
              len(stand.state().get('orders') or []) == before_restart_orders
              and before_restart_orders > 0,
              {'before': before_restart_orders,
               'after': len(stand.state().get('orders') or [])})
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
              and restart_state['values'].get(
                  'shop.products.moderation.payment_mode') == 'free')
        ed.locator('[data-shop-admin-saved-tariffs] summary').click()
        page.wait_for_timeout(120)
        restart_prices = [
            ed.locator('[data-shop-tier-price]').nth(i).input_value()
            for i in range(ed.locator('[data-shop-tier-price]').count())]
        check('b.restart_saved_values',
              restart_prices == ['11', '22', '444', '333']
              and service_snapshot(
                  stand, ('shop.products.moderation.', 'shop.moderation.'))
              == restored_mod_values,
              {'prices': restart_prices})
        # Return to paid and compare exact full snapshot including mode keys.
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
        paid_after = service_snapshot(
            stand, ('shop.products.moderation.', 'shop.moderation.'))
        paid_expected = dict(restored_mod_values)
        paid_expected['shop.products.moderation.payment_mode'] = 'paid'
        check('b.paid_return_exact_snapshot',
              paid_after == paid_expected,
              dict_diff(paid_expected, paid_after))
        close_editor(page)

        # Other four services: edit/save real saved config while free, return
        # exact values to paid; full snapshots include .payment_mode.
        other_results = {}

        # ── Task fixed price ──
        ed = open_category(page, 'task')
        ed.locator('[data-shop-admin-price]').fill('137')
        save_editor(page)
        task_paid = service_snapshot(stand, ('shop.products.task.',))
        ed = open_category(page, 'task')
        ed.locator('[data-shop-admin-payment-mode-option="free"]').click()
        save_editor(page)
        task_free = service_snapshot(stand, ('shop.products.task.',))
        check('b.task_free_mode_preserves',
              task_free == {**task_paid,
                            'shop.products.task.payment_mode': 'free'},
              dict_diff({**task_paid,
                         'shop.products.task.payment_mode': 'free'}, task_free))
        ed = open_category(page, 'task')
        check('b.task_free_saved_price_visible',
              ed.locator('[data-shop-admin-price]').input_value() == '137',
              ed.locator('[data-shop-admin-price]').input_value())
        ed.locator('[data-shop-admin-price]').fill('149')
        save_editor(page)
        task_free_edited = service_snapshot(stand, ('shop.products.task.',))
        check('b.task_free_edit_saved_price',
              task_free_edited.get('shop.products.task.price_xtr') == 149
              and task_free_edited.get(
                  'shop.products.task.payment_mode') == 'free',
              task_free_edited)
        # Chat inherits global service free and still shows the real saved
        # fixed price, not the effective 0.
        bctx, bpage, berrs = open_ctx(
            browser, meta, owner=True, chat_id=chat_b)
        goto_shop(bpage, stand.base)
        open_admin(bpage)
        bed = open_category(bpage, 'task')
        check('b.task_chat_inherit_free_shows_saved_price',
              bed.locator('[data-shop-admin-price]').input_value() == '149',
              bed.locator('[data-shop-admin-price]').input_value())
        close_editor(bpage)
        check('b.task_chat_inherit_no_errors', not berrs, berrs)
        bctx.close()
        ed = open_category(page, 'task')
        ed.locator('[data-shop-admin-payment-mode-option="paid"]').click()
        save_editor(page)
        task_paid_returned = service_snapshot(stand, ('shop.products.task.',))
        task_paid_expected = {**task_paid,
                              'shop.products.task.price_xtr': 149,
                              'shop.products.task.payment_mode': 'paid'}
        check('b.task_paid_restores_exact',
              task_paid_returned == task_paid_expected,
              dict_diff(task_paid_expected, task_paid_returned))
        other_results['task'] = True

        # ── Avatar duration grid ──
        av_before = service_snapshot(stand, ('shop.products.avatar.',))
        ed = open_category(page, 'avatar')
        ed.locator('[data-shop-admin-payment-mode-option="free"]').click()
        save_editor(page)
        av_free = service_snapshot(stand, ('shop.products.avatar.',))
        expected_av_free = {**av_before,
                            'shop.products.avatar.payment_mode': 'free'}
        check('b.avatar_free_mode_preserves',
              av_free == expected_av_free,
              dict_diff(expected_av_free, av_free))
        ed = open_category(page, 'avatar')
        details = ed.locator('[data-shop-admin-saved-tariffs]')
        if details.get_attribute('open') is None:
            details.locator('summary').click()
            page.wait_for_timeout(120)
        av_prices = [ed.locator('[data-shop-tier-price]').nth(i).input_value()
                     for i in range(ed.locator('[data-shop-tier-price]').count())]
        check('b.avatar_free_saved_tiers_visible',
              av_prices == ['5', '15'], av_prices)
        ed.locator('[data-shop-tier-price]').first.fill('9')
        ed.locator('[data-shop-tier-name]').first.fill('Час плюс')
        save_editor(page)
        av_free_edited = service_snapshot(stand, ('shop.products.avatar.',))
        av_tiers = av_free_edited.get('shop.products.avatar.tiers') or []
        check('b.avatar_free_edit_saved_tiers',
              av_tiers and av_tiers[0].get('price_xtr') == 9
              and av_tiers[0].get('name') == 'Час плюс'
              and av_free_edited.get(
                  'shop.products.avatar.payment_mode') == 'free',
              av_tiers[:1])
        ed = open_category(page, 'avatar')
        ed.locator('[data-shop-admin-payment-mode-option="paid"]').click()
        save_editor(page)
        av_paid_ret = service_snapshot(stand, ('shop.products.avatar.',))
        expected_av_paid = {**av_free_edited,
                            'shop.products.avatar.payment_mode': 'paid'}
        check('b.avatar_paid_restores_saved_tiers',
              av_paid_ret == expected_av_paid,
              dict_diff(expected_av_paid, av_paid_ret))
        other_results['avatar'] = True

        # ── Generations: full live validation in free mode + saved price ──
        ed = open_category(page, 'image_generation')
        check('b.generations_hint_unlimited',
              '0 — безлимит.' in ed.inner_text()
              and '0 — отключить бесплатные генерации.' not in ed.inner_text(),
              ed.locator('[data-shop-admin-image-generation]').inner_text()[:400])
        ed.locator('[data-shop-admin-price]').fill('44')
        save_editor(page)
        img_paid = service_snapshot(
            stand, ('shop.products.image_generation.', 'billing.image_',
                    'limits.image_'))
        ed = open_category(page, 'image_generation')
        ed.locator('[data-shop-admin-payment-mode-option="free"]').click()
        save_editor(page)
        img_free = service_snapshot(
            stand, ('shop.products.image_generation.', 'billing.image_',
                    'limits.image_'))
        expected_img_free = {**img_paid,
                             'shop.products.image_generation.payment_mode': 'free'}
        check('b.generations_free_mode_preserves',
              img_free == expected_img_free,
              dict_diff(expected_img_free, img_free))
        ed = open_category(page, 'image_generation')
        check('b.generations_free_saved_price_visible',
              ed.locator('[data-shop-admin-price]').input_value() == '44',
              ed.locator('[data-shop-admin-price]').input_value())
        ed.locator('[data-shop-admin-price]').fill('55')
        ed.locator('#shop-pack-size').fill('1.5')
        page.wait_for_timeout(40)
        check('b.generations_invalid_pack_in_free_mode',
              ed.locator('[data-shop-admin-image-pack-error]').inner_text()
              == 'Размер пакета — целое число больше нуля.')
        ed.locator('#shop-free-daily').fill('abc')
        page.wait_for_timeout(40)
        check('b.generations_invalid_free_daily_in_free_mode',
              ed.locator('[data-shop-admin-image-free-error]').inner_text()
              == 'Суточная квота — целое число ≥ 0.')
        ed.locator('#shop-pack-size').fill('7')
        ed.locator('#shop-free-daily').fill('0')
        page.wait_for_timeout(40)
        check('b.generations_free_validation_clears',
              ed.locator('[data-shop-admin-image-pack-error]').count() == 0
              and ed.locator('[data-shop-admin-image-free-error]').count() == 0)
        save_editor(page)
        img_free_edited = service_snapshot(
            stand, ('shop.products.image_generation.', 'billing.image_',
                    'limits.image_'))
        check('b.generations_free_edit_saved_values',
              img_free_edited.get(
                  'shop.products.image_generation.price_xtr') == 55
              and img_free_edited.get('billing.image_paid_pack_size') == 7
              and img_free_edited.get(
                  'limits.image_free_per_user_per_chat_daily') == 0
              and img_free_edited.get(
                  'shop.products.image_generation.payment_mode') == 'free',
              img_free_edited)
        ed = open_category(page, 'image_generation')
        ed.locator('[data-shop-admin-payment-mode-option="paid"]').click()
        save_editor(page)
        img_paid_ret = service_snapshot(
            stand, ('shop.products.image_generation.', 'billing.image_',
                    'limits.image_'))
        check('b.generations_paid_restores_exact',
              img_paid_ret.get(
                  'shop.products.image_generation.payment_mode') == 'paid'
              and img_paid_ret.get(
                  'shop.products.image_generation.price_xtr') == 55
              and img_paid_ret.get('limits.image_free_per_user_per_chat_daily') == 0,
              img_paid_ret)
        other_results['image_generation'] = True

        # ── Personality saved tariffs/free + independent mixed modes ──
        pers_before = service_snapshot(
            stand, ('shop.products.personality.', 'shop.products.personality_vote.'))
        ed = open_category(page, 'personality')
        ed.locator('[data-shop-admin-payment-mode-option="free"]').click()
        save_editor(page)
        pers_free = service_snapshot(
            stand, ('shop.products.personality.', 'shop.products.personality_vote.'))
        expected_pers_free = dict(pers_before)
        expected_pers_free['shop.products.personality.payment_mode'] = 'free'
        expected_pers_free['shop.products.personality_vote.payment_mode'] = 'free'
        check('b.personality_free_preserves',
              pers_free == expected_pers_free,
              dict_diff(expected_pers_free, pers_free))
        ed = open_category(page, 'personality')
        check('b.personality_free_caption_collapsed',
              ed.locator('[data-shop-admin-saved-tariffs-caption]').is_visible()
              and ed.locator('[data-shop-admin-saved-tariffs]').get_attribute('open') is None)
        ed.locator('[data-shop-admin-saved-tariffs] summary').click()
        page.wait_for_timeout(120)
        ed.locator('[data-shop-tier-price]').first.fill('111')
        ed.locator('[data-shop-admin-method-price="vote"]').fill('31')
        save_editor(page)
        pers_free_edited = service_snapshot(
            stand, ('shop.products.personality.', 'shop.products.personality_vote.'))
        check('b.personality_free_edit_saved_values',
              (pers_free_edited.get('shop.products.personality.tiers') or [{}])[0].get('price_xtr') == 111
              and pers_free_edited.get('shop.products.personality_vote.price_xtr') == 31
              and pers_free_edited.get('shop.products.personality.payment_mode') == 'free'
              and pers_free_edited.get('shop.products.personality_vote.payment_mode') == 'free',
              pers_free_edited)
        ed = open_category(page, 'personality')
        ed.locator('[data-shop-admin-payment-mode-option="paid"]').click()
        save_editor(page)
        pers_paid_ret = service_snapshot(
            stand, ('shop.products.personality.', 'shop.products.personality_vote.'))
        check('b.personality_paid_restores_exact',
              pers_paid_ret.get('shop.products.personality.payment_mode') == 'paid'
              and pers_paid_ret.get('shop.products.personality_vote.payment_mode') == 'paid'
              and (pers_paid_ret.get('shop.products.personality.tiers') or [{}])[0].get('price_xtr') == 111
              and pers_paid_ret.get('shop.products.personality_vote.price_xtr') == 31,
              pers_paid_ret)

        # Independent per-method modes: immediate free, vote paid; survive reload
        # and show mixed state correctly (no free caption / collapsed tariffs).
        ed = open_category(page, 'personality')
        ed.locator('[data-shop-admin-method-payment-option="immediate:free"]').click()
        ed.locator('[data-shop-admin-method-payment-option="vote:paid"]').click()
        save_editor(page)
        pers_mixed = service_snapshot(
            stand, ('shop.products.personality.', 'shop.products.personality_vote.'))
        check('b.personality_mixed_modes_saved',
              pers_mixed.get('shop.products.personality.payment_mode') == 'free'
              and pers_mixed.get('shop.products.personality_vote.payment_mode') == 'paid',
              pers_mixed)
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        ed = open_category(page, 'personality')
        imm_checked = ed.locator(
            '[data-shop-admin-method-payment-option="immediate:free"]').get_attribute('aria-checked')
        vote_checked = ed.locator(
            '[data-shop-admin-method-payment-option="vote:paid"]').get_attribute('aria-checked')
        check('b.personality_mixed_modes_reopen',
              imm_checked == 'true' and vote_checked == 'true'
              and ed.locator('[data-shop-personality-mixed-note]').is_visible()
              and ed.locator('[data-shop-admin-service-free-note]').count() == 0
              and ed.locator('[data-shop-admin-saved-tariffs]').get_attribute('open') is not None,
              {'immediate': imm_checked, 'vote': vote_checked})
        close_editor(page)
        other_results['personality'] = True

        # ── Per-chat settings: free moderation + local task price ──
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
        # Chat task local price override, then explicit payment_mode=inherit
        # marker while the local positive price remains active.
        ed = open_category(chat_page, 'task')
        ed.locator('[data-shop-admin-price]').fill('222')
        save_editor(chat_page)
        ed = open_category(chat_page, 'task')
        ed.locator('[data-shop-admin-payment-mode-option="paid"]').click()
        save_editor(chat_page)
        ed = open_category(chat_page, 'task')
        ed.locator('[data-shop-admin-payment-mode-option="inherit"]').click()
        save_editor(chat_page)
        task_chat = overview_product(stand.base, meta, 'task',
                                     chat_id=chat_a)
        check('b.chat_task_local_price_with_inherit_is_active',
              task_chat and task_chat.get('payment_override') == 'inherit'
              and task_chat.get('local_pricing_override') is True
              and task_chat.get('pricing_source') == 'chat_product'
              and task_chat.get('price_xtr') == 222,
              task_chat)
        ed = open_category(chat_page, 'task')
        src_text = ed.locator('[data-shop-admin-price-source]').inner_text()
        check('b.chat_task_local_price_source_and_reset_visible',
              ed.locator('[data-shop-admin-price-reset]').count() == 1
              and ed.locator('[data-shop-admin-price-reset]').is_visible()
              and 'Настройка этого чата' in src_text
              and '222' in src_text
              and 'Общая настройка (наследуется)' not in src_text,
              src_text)
        close_editor(chat_page)
        # Explicit inherit marker without local pricing keys is not an own
        # setting custom override/reset.
        ed = open_category(chat_page, 'moderation')
        ed.locator('[data-shop-admin-payment-mode-option="inherit"]').click()
        save_editor(chat_page)
        mod_a2 = overview_product(stand.base, meta, 'moderation', chat_id=chat_a)
        ed = open_category(chat_page, 'moderation')
        check('b.chat_a_inherit_restored',
              mod_a2 and mod_a2.get('payment_mode') == 'paid'
              and mod_a2.get('payment_override') == 'inherit'
              and mod_a2.get('local_pricing_override') is False
              and ed.locator('[data-shop-admin-price-reset]').count() == 0
              and ed.locator(
                  '[data-shop-admin-payment-mode-option="inherit"]'
              ).get_attribute('aria-checked') == 'true', mod_a2)
        # Independent per-method modes in chat scope (opposite of global
        # mixed state): immediate paid, vote free; persisted per product.
        close_editor(chat_page)
        ed = open_category(chat_page, 'personality')
        ed.locator(
            '[data-shop-admin-method-payment-option="immediate:paid"]').click()
        ed.locator(
            '[data-shop-admin-method-payment-option="vote:free"]').click()
        save_editor(chat_page)
        pers_chat = overview_product(stand.base, meta, 'personality',
                                     chat_id=chat_a)
        vote_chat = overview_product(stand.base, meta, 'personality_vote',
                                     chat_id=chat_a)
        check('b.chat_personality_independent_method_modes',
              pers_chat and vote_chat
              and pers_chat.get('payment_override') == 'paid'
              and vote_chat.get('payment_override') == 'free',
              {'immediate': pers_chat and pers_chat.get('payment_override'),
               'vote': vote_chat and vote_chat.get('payment_override')})
        # Keep local task and personality overrides and set moderation chat
        # free again for the global free/restart preservation proof.
        ed = open_category(chat_page, 'moderation')
        ed.locator('[data-shop-admin-payment-mode-option="free"]').click()
        save_editor(chat_page)
        chat_ctx.close()

        # ── Global shop free + reload + same-root restart + restore ──
        pre_global = full_stand_state(stand)
        page.locator('[data-shop-global-payment-option="free"]').click()
        page.wait_for_function(
            "() => { var el = document.querySelector('[data-shop-global-payment-state]');"
            " return el && el.innerText.indexOf("
            "'Все включенные услуги бесплатны.') >= 0; }", timeout=15000)
        wait_state(stand.base, lambda st: (
            st.get('values', {}).get('shop.payment_mode') == 'free'))
        page.wait_for_function(
            "() => !window.__adminbotVm.shopGlobalPaymentSaving", timeout=15000)
        global_note = page.locator('[data-shop-global-payment-state]').inner_text()
        check('b.global_free_caption',
              'Все включенные услуги бесплатны. Сохраненные цены и тарифы не изменяются.'
              in global_note, global_note)
        after_global_free = full_stand_state(stand)
        expected_global_free = {
            'values': {**pre_global['values'], 'shop.payment_mode': 'free'},
            'chat_overrides': pre_global['chat_overrides'],
        }
        check('b.global_free_preserves_every_key_including_modes',
              after_global_free == expected_global_free,
              {'values': dict_diff(expected_global_free['values'],
                                   after_global_free['values']),
               'chats': dict_diff(expected_global_free['chat_overrides'],
                                  after_global_free['chat_overrides'])})
        screenshot(page, 'scenario-b-global-free-desktop.png')
        ed = open_category(page, 'task')
        check('b.global_free_saved_fixed_price_visible',
              ed.locator('[data-shop-admin-price]').input_value() == '149',
              ed.locator('[data-shop-admin-price]').input_value())
        close_editor(page)
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        check('b.global_free_reload',
              full_stand_state(stand) == expected_global_free
              and page.locator(
                  '[data-shop-global-payment-option="free"]'
              ).get_attribute('aria-checked') == 'true')
        # Same-root restart while global shop is free.
        old_pid2 = stand.proc.pid
        stand.stop()
        stand = Stand(root, 48132)
        stand.start()
        meta = stand.meta
        check('b.global_restart_same_root_new_process',
              stand.proc.pid != old_pid2,
              {'old': old_pid2, 'new': stand.proc.pid})
        check('b.global_free_persisted_after_restart',
              full_stand_state(stand) == expected_global_free,
              {'values': dict_diff(expected_global_free['values'],
                                   full_stand_state(stand)['values']),
               'chats': dict_diff(expected_global_free['chat_overrides'],
                                  full_stand_state(stand)['chat_overrides'])})
        ctx.close()
        ctx, page, errs = open_ctx(browser, meta, owner=True,
                                   global_scope=True)
        goto_shop(page, stand.base)
        open_admin(page)
        check('b.global_free_ui_after_restart',
              page.locator(
                  '[data-shop-global-payment-option="free"]'
              ).get_attribute('aria-checked') == 'true')
        page.locator('[data-shop-global-payment-option="services"]').click()
        page.wait_for_function(
            "() => { var el = document.querySelector('[data-shop-global-payment-state]');"
            " return el && el.innerText.indexOf("
            "'Цены и тарифы каждой услуги') >= 0; }", timeout=15000)
        wait_state(stand.base, lambda st: (
            st.get('values', {}).get('shop.payment_mode') == 'services'))
        page.wait_for_function(
            "() => !window.__adminbotVm.shopGlobalPaymentSaving", timeout=15000)
        after_restore = full_stand_state(stand)
        check('b.global_services_restores_all_keys_including_modes_and_chats',
              after_restore == pre_global,
              {'values': dict_diff(pre_global['values'],
                                   after_restore['values']),
               'chats': dict_diff(pre_global['chat_overrides'],
                                  after_restore['chat_overrides'])})
        screenshot(page, 'scenario-b-global-restored-desktop.png')

        CAPTURED['scenario_b'] = {
            'paid_snapshot': paid_mod_values,
            'restart_prices': restart_prices,
            'other_services': other_results,
            'chat_a': mod_a2,
            'chat_b': mod_b,
            'personality_mixed': pers_mixed,
            'global_pre': pre_global,
            'global_restored': after_restore,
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
        perm = ed.locator('[data-shop-admin-permissions]')
        perm.scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        pbox = perm.bounding_box()
        check('c.chat_permissions_scrolled_visible_desktop',
              pbox and pbox['y'] < 900 and pbox['y'] + pbox['height'] > 0,
              pbox)
        screenshot(page, 'scenario-c-permissions-chat-desktop-scrolled.png')
        close_editor(page)
        # Mobile 320 chat permissions section.
        mctx, mpage, merrs = open_ctx(browser, meta, owner=True,
                                      chat_id=chat_a, width=320, height=640)
        goto_shop(mpage, stand.base)
        open_admin(mpage)
        med = open_category(mpage, 'moderation')
        mperm = med.locator('[data-shop-admin-permissions]')
        mperm.scroll_into_view_if_needed()
        mpage.wait_for_timeout(150)
        mbox = mperm.bounding_box()
        check('c.chat_permissions_scrolled_visible_320',
              mbox and mbox['y'] < 640 and mbox['y'] + mbox['height'] > 0
              and mpage.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 1,
              mbox)
        screenshot(mpage, 'scenario-c-permissions-chat-320-scrolled.png')
        check('c.chat_320_no_errors', not merrs, merrs)
        mctx.close()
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
        gperm = ged.locator('[data-shop-admin-permissions]')
        gperm.scroll_into_view_if_needed()
        gpage.wait_for_timeout(150)
        gpbox = gperm.bounding_box()
        check('c.global_permissions_scrolled_visible_desktop',
              gpbox and gpbox['y'] < 900 and gpbox['y'] + gpbox['height'] > 0,
              gpbox)
        screenshot(gpage, 'scenario-c-permissions-global-desktop-scrolled.png')
        # Mobile 320 global permissions section.
        gmctx, gmpage, gmerrs = open_ctx(
            browser, meta, owner=True, global_scope=True,
            width=320, height=640)
        goto_shop(gmpage, stand.base)
        open_admin(gmpage)
        gmed = open_category(gmpage, 'moderation')
        gmperm = gmed.locator('[data-shop-admin-permissions]')
        gmperm.scroll_into_view_if_needed()
        gmpage.wait_for_timeout(150)
        gmbox = gmperm.bounding_box()
        check('c.global_permissions_scrolled_visible_320',
              gmbox and gmbox['y'] < 640 and gmbox['y'] + gmbox['height'] > 0
              and gmpage.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 1,
              gmbox)
        screenshot(gmpage, 'scenario-c-permissions-global-320-scrolled.png')
        check('c.global_320_no_errors', not gmerrs, gmerrs)
        gmctx.close()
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
        # Cached card click: modal shell + skeleton must be observable before
        # the next paint fills the cached form (no network request/fake wait).
        cached_open = page.evaluate("""async () => {
          const t0 = performance.now();
          const row = document.querySelector(
            '[data-shop-admin-product="moderation"]');
          row.click();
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
            setTimeout(() => { obs.disconnect(); resolve(); }, 500);
          });
          return {
            elapsed_ms: performance.now() - t0,
            skeleton: !!document.querySelector('[data-shop-admin-skeleton]'),
            modal: !!document.querySelector('[data-shop-admin-editor]'),
          };
        }""")
        check('d.cached_card_click_skeleton_immediate',
              cached_open['skeleton'] and cached_open['modal']
              and cached_open['elapsed_ms'] < 500, cached_open)
        page.wait_for_function(
            "() => { var v = window.__adminbotVm; var d = v && v.shopAdminDraft;"
            " return !!document.querySelector('[data-shop-admin-editor]')"
            " && !!d && !d.loading && !d.loadError; }", timeout=10000)
        close_editor(page)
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
                title_box = red.locator('.shop-modal__title').bounding_box()
                scope_box = red.locator('.shop-editor-scope').bounding_box()
                close_box = red.locator('.shop-modal__close').bounding_box()
                header_order_ok = (
                    title_box['x'] <= scope_box['x'] + 1
                    and scope_box['x'] <= close_box['x'] + 1)
                ok = (overflow <= 1
                      and panel['x'] >= -1 and panel['y'] >= -1
                      and panel['x'] + panel['width'] <= width + 1
                      and panel['y'] + panel['height'] <= height + 1
                      and head['y'] >= panel['y'] - 1
                      and foot['y'] + foot['height'] <= panel['y'] + panel['height'] + 1
                      and save['height'] >= (44 if width <= 600 else 39)
                      and cancel['height'] >= (44 if width <= 600 else 39)
                      and (width > 600 or header_order_ok))
                if width <= 600:
                    ok = ok and abs(save['width'] - cancel['width']) <= 2
                responsive[f'{width}x{height}'] = {
                    'panel': panel, 'head': head, 'foot': foot,
                    'save': save, 'cancel': cancel, 'overflow': overflow,
                    'title': title_box, 'scope': scope_box,
                    'close': close_box, 'header_order_ok': header_order_ok,
                    'ok': ok}
                check(f'd.mobile_header_order.{width}x{height}',
                      width > 600 or header_order_ok,
                      {'title': title_box, 'scope': scope_box,
                       'close': close_box})
                check(f'd.responsive.{width}x{height}', ok,
                      responsive[f'{width}x{height}'])
                if width in (1440, 768, 390, 320):
                    screenshot(rpage, f'scenario-d-moderation-{width}x{height}.png')
                if width in (390, 320):
                    screenshot(rpage, f'scenario-d-mobile-header-{width}x{height}.png')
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
              and 'Пакеты генераций' in text and 'Цена пакета, ★' in text
              and '0 — безлимит.' in text
              and '0 — отключить бесплатные генерации.' not in text)
        screenshot(page, 'scenario-d-generations-editor-1440.png')
        close_editor(page)
        # Mobile Generations editor screenshot + scrolled quota/pack section.
        gctx, gpage, gerrs = open_ctx(
            browser, meta, owner=True, global_scope=True,
            width=320, height=640)
        goto_shop(gpage, stand.base)
        open_admin(gpage)
        ged = open_category(gpage, 'image_generation')
        screenshot(gpage, 'scenario-d-generations-editor-320.png')
        gsect = ged.locator('[data-shop-admin-image-generation]')
        gsect.scroll_into_view_if_needed()
        gpage.wait_for_timeout(150)
        gbox = gsect.bounding_box()
        check('d.generations_320_scrolled_visible',
              gbox and gbox['y'] < 640 and gbox['y'] + gbox['height'] > 0,
              gbox)
        screenshot(gpage, 'scenario-d-generations-scrolled-320.png')
        check('d.generations_320_no_errors', not gerrs, gerrs)
        gctx.close()
        CAPTURED['scenario_d'] = {
            'responsive': responsive,
            'post_count': post_count,
            'price_errors': True,
        }
        check('d.page_no_errors', not errs, errs)
        ctx.close()
    finally:
        stand.stop()


def scenario_e(browser):
    print('--- Scenario E: personality vote local override/reset ---', flush=True)
    root = BASE_TMP / 'e'
    if root.exists():
        shutil.rmtree(root)
    stand = Stand(root, 48135)
    stand.start()
    try:
        meta = stand.meta
        chat_a = meta['chats'][0]['chat_id']
        ctx, page, errs = open_ctx(browser, meta, owner=True, chat_id=chat_a)
        goto_shop(page, stand.base)
        open_admin(page)
        # Immediate method: local tier override 123.
        ed = open_category(page, 'personality')
        details = ed.locator('[data-shop-admin-saved-tariffs]')
        if details.get_attribute('open') is None:
            details.locator('summary').click()
            page.wait_for_timeout(120)
        ed.locator('[data-shop-tier-price]').first.fill('123')
        save_editor(page)
        # Vote method: local fixed price 50, then explicit inherit marker.
        ed = open_category(page, 'personality')
        ed.locator('[data-shop-admin-method-price="vote"]').fill('50')
        save_editor(page)
        ed = open_category(page, 'personality')
        ed.locator(
            '[data-shop-admin-method-payment-option="vote:paid"]').click()
        save_editor(page)
        ed = open_category(page, 'personality')
        ed.locator(
            '[data-shop-admin-method-payment-option="vote:inherit"]').click()
        save_editor(page)
        imm = overview_product(stand.base, meta, 'personality', chat_id=chat_a)
        vote = overview_product(stand.base, meta, 'personality_vote',
                                chat_id=chat_a)
        check('e.personality_vote_local_with_inherit_active',
              vote and vote.get('payment_override') == 'inherit'
              and vote.get('local_pricing_override') is True
              and vote.get('pricing_source') == 'chat_product'
              and vote.get('price_xtr') == 50,
              vote)
        check('e.immediate_local_still_active',
              imm and imm.get('local_pricing_override') is True
              and imm.get('pricing_source') == 'chat_product'
              and (imm.get('tiers') or [{}])[0].get('price_xtr') == 123,
              imm)

        ed = open_category(page, 'personality')
        imm_source = ed.locator('[data-shop-admin-price-source]').first.inner_text()
        vote_source = ed.locator(
            '[data-shop-admin-vote-price-source]').inner_text()
        check('e.vote_card_own_source_and_reset_visible',
              ed.locator(
                  '[data-shop-admin-method-price-reset="vote"]').count() == 1
              and ed.locator(
                  '[data-shop-admin-method-price-reset="vote"]').is_visible()
              and 'Настройка этого чата' in vote_source
              and '50' in vote_source
              and 'Общая настройка (наследуется)' not in vote_source,
              vote_source)
        check('e.immediate_selected_source_visible',
              'Настройка этого чата' in imm_source and '123' in imm_source,
              imm_source)
        # Switching selected method tabs updates the selected source/reset.
        ed.locator('[data-shop-admin-method-tab="vote"]').click()
        page.wait_for_timeout(100)
        vote_selected_source = ed.locator(
            '[data-shop-admin-vote-price-source]').inner_text()
        visible_vote_sources = ed.locator(
            '[data-shop-admin-vote-price-source]:visible').count()
        visible_tariff_sources = ed.locator(
            '[data-shop-admin-price-source]:visible').count()
        visible_vote_resets = ed.locator(
            '[data-shop-admin-method-price-reset="vote"]:visible').count()
        visible_tariff_resets = ed.locator(
            '[data-shop-admin-price-reset]:visible').count()
        modal_text = ed.inner_text()
        check('e.vote_tab_selected_single_source_reset',
              'Настройка этого чата' in vote_selected_source
              and '50' in vote_selected_source
              and visible_vote_sources == 1
              and visible_tariff_sources == 0
              and visible_vote_resets == 1
              and visible_tariff_resets == 0
              and modal_text.count(
                  'Настройка этого чата. Действует: 50 ★.') == 1
              and modal_text.count('Вернуть общую настройку') == 1,
              {'source': vote_selected_source,
               'sources': [visible_vote_sources, visible_tariff_sources],
               'resets': [visible_vote_resets, visible_tariff_resets],
               'text_count': modal_text.count(
                   'Настройка этого чата. Действует: 50 ★.'),
               'button_text_count': modal_text.count(
                   'Вернуть общую настройку')})
        screenshot(page, 'scenario-e-vote-method-source-reset.png')
        ed.locator('[data-shop-admin-method-tab="immediate"]').click()
        page.wait_for_timeout(100)
        imm_selected_source = ed.locator(
            '[data-shop-admin-price-source]').first.inner_text()
        check('e.immediate_tab_selected_source_visible',
              'Настройка этого чата' in imm_selected_source
              and '123' in imm_selected_source,
              imm_selected_source)

        # Reset the vote method via its card while immediate is selected:
        # only personality_vote keys are removed; immediate stays local.
        page.once('dialog', lambda dialog: dialog.accept())
        ed.locator('[data-shop-admin-method-price-reset="vote"]').click()
        page.wait_for_selector('[data-shop-admin-editor]', state='detached',
                               timeout=20000)
        page.wait_for_timeout(300)
        vote_after = overview_product(stand.base, meta, 'personality_vote',
                                      chat_id=chat_a)
        imm_after = overview_product(stand.base, meta, 'personality',
                                     chat_id=chat_a)
        check('e.vote_reset_only_vote_local_keys',
              vote_after
              and vote_after.get('local_pricing_override') is False
              and vote_after.get('pricing_source') == 'global_product'
              and vote_after.get('price_xtr') == 25,
              vote_after)
        check('e.vote_reset_keeps_immediate_local',
              imm_after
              and imm_after.get('local_pricing_override') is True
              and imm_after.get('pricing_source') == 'chat_product'
              and (imm_after.get('tiers') or [{}])[0].get('price_xtr') == 123,
              imm_after)
        ed = open_category(page, 'personality')
        check('e.after_reset_vote_inherited_no_reset',
              ed.locator(
                  '[data-shop-admin-method-price-reset="vote"]').count() == 0
              and 'Общая настройка (наследуется)' in
              ed.locator('[data-shop-admin-vote-price-source]').inner_text()
              and ed.locator('[data-shop-admin-price-reset]').is_visible(),
              ed.locator('[data-shop-admin-vote-price-source]').inner_text())
        screenshot(page, 'scenario-e-after-vote-reset.png')
        close_editor(page)
        check('e.page_no_errors', not errs, errs)
        CAPTURED['scenario_e'] = {
            'vote_before': vote,
            'immediate_before': imm,
            'vote_after': vote_after,
            'immediate_after': imm_after,
        }
        ctx.close()
    finally:
        stand.stop()


def scenario_f(browser):
    print('--- Scenario F: dormant legacy pricing ignored under inherit ---',
          flush=True)
    root = BASE_TMP / 'f'
    if root.exists():
        shutil.rmtree(root)
    stand = Stand(root, 48136)
    stand.start()
    try:
        meta = stand.meta
        chat_a = meta['chats'][0]['chat_id']
        st, cfg = api(stand.base, meta, 'POST', '/__stand__/config', body={
            'set': {
                'shop.payment_mode': 'services',
                'shop.products.task.pricing_mode': 'fixed',
                'shop.products.task.price_xtr': 500,
                'shop.products.task.payment_mode': 'paid',
                'shop.products.personality_vote.pricing_mode': 'fixed',
                'shop.products.personality_vote.price_xtr': 25,
                'shop.products.personality_vote.payment_mode': 'paid',
                'shop.products.image_generation.pricing_mode': 'fixed',
                'shop.products.image_generation.price_xtr': 55,
                'billing.image_pack_price_xtr': 55,
                'shop.products.image_generation.payment_mode': 'paid',
                'shop.products.personality.pricing_mode': 'tiers',
                'shop.products.personality.payment_mode': 'paid',
                'shop.products.personality.tiers': [
                    {'tier_id': 'pt1', 'name': 'Час',
                     'duration_seconds': 3600, 'price_xtr': 100}],
                'shop.products.avatar.pricing_mode': 'tiers',
                'shop.products.avatar.payment_mode': 'paid',
                'shop.products.avatar.tiers': [
                    {'tier_id': 'at1', 'name': 'Час',
                     'duration_seconds': 3600, 'price_xtr': 120}],
            },
        })
        check('f.global_paid_config_set', st == 200, cfg)
        dormant = {
            'shop.products.task.pricing_mode': 'free',
            'shop.products.task.price_xtr': 0,
            'shop.products.task.payment_mode': 'inherit',
            'shop.products.personality_vote.pricing_mode': 'free',
            'shop.products.personality_vote.price_xtr': 0,
            'shop.products.personality_vote.payment_mode': 'inherit',
            'shop.products.image_generation.pricing_mode': 'free',
            'shop.products.image_generation.price_xtr': 0,
            'shop.products.image_generation.payment_mode': 'inherit',
            'shop.products.personality.pricing_mode': 'free',
            'shop.products.personality.price_xtr': 0,
            'shop.products.personality.payment_mode': 'inherit',
            'shop.products.avatar.pricing_mode': 'free',
            'shop.products.avatar.price_xtr': 0,
            'shop.products.avatar.payment_mode': 'inherit',
        }
        st, chat_cfg = api(stand.base, meta, 'POST',
                           '/__stand__/chat_config', body={
                               'chat_id': chat_a, 'overrides': dormant,
                           })
        check('f.dormant_legacy_chat_overrides_set',
              st == 200 and all(
                  chat_cfg.get('overrides', {}).get(k) == v
                  for k, v in dormant.items()), chat_cfg)
        task = overview_product(stand.base, meta, 'task', chat_id=chat_a)
        vote = overview_product(stand.base, meta, 'personality_vote',
                                chat_id=chat_a)
        image = overview_product(stand.base, meta, 'image_generation',
                                 chat_id=chat_a)
        check('f.task_payload_effective_saved_global',
              task and task.get('pricing_source') == 'global_product'
              and task.get('price_xtr') == 500
              and task.get('saved_pricing_mode') == 'fixed'
              and task.get('saved_price_xtr') == 500
              and task.get('local_pricing_override') is False,
              task)
        check('f.vote_payload_effective_saved_global',
              vote and vote.get('pricing_source') == 'global_product'
              and vote.get('price_xtr') == 25
              and vote.get('saved_pricing_mode') == 'fixed'
              and vote.get('saved_price_xtr') == 25
              and vote.get('local_pricing_override') is False,
              vote)
        check('f.image_payload_effective_saved_global',
              image and image.get('pricing_source') == 'global_product'
              and image.get('price_xtr') == 55
              and image.get('saved_pricing_mode') == 'fixed'
              and image.get('saved_price_xtr') == 55
              and image.get('local_pricing_override') is False,
              image)
        persona_paid = overview_product(stand.base, meta, 'personality',
                                        chat_id=chat_a)
        avatar_paid = overview_product(stand.base, meta, 'avatar',
                                       chat_id=chat_a)
        check('f.tiered_paid_payload_saved_global',
              persona_paid
              and persona_paid.get('pricing_mode') == 'tiers'
              and persona_paid.get('pricing_source') == 'global_product'
              and persona_paid.get('saved_pricing_mode') == 'tiers'
              and [t.get('price_xtr') for t in persona_paid.get('tiers', [])]
              == [100]
              and persona_paid.get('local_pricing_override') is False
              and avatar_paid
              and avatar_paid.get('pricing_mode') == 'tiers'
              and avatar_paid.get('pricing_source') == 'global_product'
              and [t.get('price_xtr') for t in avatar_paid.get('tiers', [])]
              == [120]
              and avatar_paid.get('local_pricing_override') is False,
              {'personality': persona_paid, 'avatar': avatar_paid})

        ctx, page, errs = open_ctx(browser, meta, owner=True, chat_id=chat_a)
        goto_shop(page, stand.base)
        open_admin(page)
        ed = open_category(page, 'task')
        task_value = ed.locator('[data-shop-admin-price]').input_value()
        task_source = ed.locator(
            '[data-shop-admin-price-source]').inner_text()
        check('f.task_dormant_editor_shows_effective_global',
              task_value == '500'
              and 'Общая настройка (наследуется)' in task_source
              and 'Действует: 500 ★' in task_source
              and 'бесплатно' not in task_source
              and ed.locator('[data-shop-admin-price-reset]').count() == 0,
              {'value': task_value, 'source': task_source})
        screenshot(page, 'scenario-f-task-dormant-legacy.png')
        close_editor(page)

        ed = open_category(page, 'image_generation')
        image_value = ed.locator('[data-shop-admin-price]').input_value()
        image_source = ed.locator(
            '[data-shop-admin-price-source]').inner_text()
        check('f.image_dormant_editor_shows_effective_global',
              image_value == '55'
              and 'Общая настройка (наследуется)' in image_source
              and 'Действует: 55 ★' in image_source
              and 'бесплатно' not in image_source
              and ed.locator('[data-shop-admin-price-reset]').count() == 0,
              {'value': image_value, 'source': image_source})
        close_editor(page)

        ed = open_category(page, 'personality')
        vote_value = ed.locator(
            '[data-shop-admin-method-price="vote"]').input_value()
        vote_source = ed.locator(
            '[data-shop-admin-vote-price-source]').inner_text()
        check('f.vote_dormant_editor_shows_effective_global',
              vote_value == '25'
              and 'Общая настройка (наследуется)' in vote_source
              and 'Действует: 25 ★' in vote_source
              and 'бесплатно' not in vote_source
              and ed.locator(
                  '[data-shop-admin-method-price-reset="vote"]').count() == 0,
              {'value': vote_value, 'source': vote_source})
        ed.locator('[data-shop-admin-method-tab="vote"]').click()
        page.wait_for_timeout(100)
        selected_vote_source = ed.locator(
            '[data-shop-admin-vote-price-source]').inner_text()
        check('f.vote_tab_dormant_single_global_source_no_reset',
              'Общая настройка (наследуется)' in selected_vote_source
              and 'Действует: 25 ★' in selected_vote_source
              and ed.locator(
                  '[data-shop-admin-vote-price-source]:visible').count() == 1
              and ed.locator(
                  '[data-shop-admin-price-source]:visible').count() == 0
              and ed.locator(
                  '[data-shop-admin-method-price-reset="vote"]:visible'
              ).count() == 0,
              selected_vote_source)
        screenshot(page, 'scenario-f-vote-dormant-legacy.png')
        close_editor(page)

        # Whole-shop free layer with dormant legacy local keys: payload and
        # editors still show the global saved paid prices (500/25/55), with
        # no false local reset.
        st, free_cfg = api(stand.base, meta, 'POST', '/__stand__/config',
                           body={'set': {'shop.payment_mode': 'free'}})
        check('f.shop_free_layer_set', st == 200, free_cfg)
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        task_free = overview_product(stand.base, meta, 'task', chat_id=chat_a)
        vote_free = overview_product(stand.base, meta, 'personality_vote',
                                     chat_id=chat_a)
        image_free = overview_product(stand.base, meta, 'image_generation',
                                      chat_id=chat_a)
        check('f.shop_free_payloads_saved_global',
              task_free and task_free.get('payment_mode') == 'free'
              and task_free.get('price_xtr') == 0
              and task_free.get('saved_pricing_mode') == 'fixed'
              and task_free.get('saved_price_xtr') == 500
              and task_free.get('pricing_source') == 'global_shop_free'
              and task_free.get('local_pricing_override') is False
              and vote_free and vote_free.get('payment_mode') == 'free'
              and vote_free.get('price_xtr') == 0
              and vote_free.get('saved_pricing_mode') == 'fixed'
              and vote_free.get('saved_price_xtr') == 25
              and vote_free.get('local_pricing_override') is False
              and image_free and image_free.get('payment_mode') == 'free'
              and image_free.get('price_xtr') == 0
              and image_free.get('saved_pricing_mode') == 'fixed'
              and image_free.get('saved_price_xtr') == 55
              and image_free.get('local_pricing_override') is False,
              {'task': task_free, 'vote': vote_free, 'image': image_free})
        persona_free = overview_product(stand.base, meta, 'personality',
                                        chat_id=chat_a)
        avatar_free = overview_product(stand.base, meta, 'avatar',
                                       chat_id=chat_a)
        check('f.shop_free_tiered_payloads_saved_global',
              persona_free
              and persona_free.get('payment_mode') == 'free'
              and persona_free.get('pricing_mode') == 'free'
              and persona_free.get('pricing_source') == 'global_shop_free'
              and persona_free.get('saved_pricing_mode') == 'tiers'
              and persona_free.get('has_tiers') is True
              and [(t.get('name'), t.get('duration_seconds'),
                    t.get('price_xtr'), t.get('effective_price_xtr'))
                   for t in persona_free.get('tiers', [])]
              == [('Час', 3600, 100, 0)]
              and persona_free.get('local_pricing_override') is False
              and persona_free.get('price_label') == 'Бесплатно'
              and avatar_free
              and avatar_free.get('payment_mode') == 'free'
              and avatar_free.get('pricing_mode') == 'free'
              and avatar_free.get('saved_pricing_mode') == 'tiers'
              and [(t.get('name'), t.get('duration_seconds'),
                    t.get('price_xtr'), t.get('effective_price_xtr'))
                   for t in avatar_free.get('tiers', [])]
              == [('Час', 3600, 120, 0)]
              and avatar_free.get('local_pricing_override') is False,
              {'personality': persona_free, 'avatar': avatar_free})
        ed = open_category(page, 'task')
        free_task_value = ed.locator('[data-shop-admin-price]').input_value()
        free_task_source = ed.locator(
            '[data-shop-admin-price-source]').inner_text()
        check('f.shop_free_task_editor_saved_global',
              free_task_value == '500'
              and 'Общая настройка (наследуется)' in free_task_source
              and 'Действует: бесплатно' in free_task_source
              and 'Настройка этого чата' not in free_task_source
              and ed.locator('[data-shop-admin-price-reset]').count() == 0,
              {'value': free_task_value, 'source': free_task_source})
        screenshot(page, 'scenario-f-free-task-dormant-legacy.png')
        close_editor(page)
        ed = open_category(page, 'image_generation')
        free_image_value = ed.locator(
            '[data-shop-admin-price]').input_value()
        free_image_source = ed.locator(
            '[data-shop-admin-price-source]').inner_text()
        check('f.shop_free_image_editor_saved_global',
              free_image_value == '55'
              and 'Общая настройка (наследуется)' in free_image_source
              and 'Действует: бесплатно' in free_image_source
              and ed.locator('[data-shop-admin-price-reset]').count() == 0,
              {'value': free_image_value, 'source': free_image_source})
        close_editor(page)
        ed = open_category(page, 'personality')
        free_vote_value = ed.locator(
            '[data-shop-admin-method-price="vote"]').input_value()
        free_vote_source = ed.locator(
            '[data-shop-admin-vote-price-source]').inner_text()
        check('f.shop_free_vote_editor_saved_global',
              free_vote_value == '25'
              and 'Общая настройка (наследуется)' in free_vote_source
              and 'Действует: бесплатно' in free_vote_source
              and 'Настройка этого чата' not in free_vote_source
              and ed.locator(
                  '[data-shop-admin-method-price-reset="vote"]').count() == 0,
              {'value': free_vote_value, 'source': free_vote_source})
        screenshot(page, 'scenario-f-free-vote-dormant-legacy.png')
        details = ed.locator('[data-shop-admin-saved-tariffs]')
        check('f.shop_free_personality_saved_tiers_collapsed',
              details.count() == 1 and details.get_attribute('open') is None
              and 'Сохраненные тарифы и цены' in
              ed.locator('[data-shop-admin-tariffs-summary]').inner_text()
              and ed.locator('[data-shop-admin-saved-tariffs-caption]')
              .is_visible(),
              details.get_attribute('open'))
        details.locator('summary').click()
        page.wait_for_timeout(150)
        tier_price = ed.locator('[data-shop-tier-price]').first
        check('f.shop_free_personality_saved_tiers_visible',
              tier_price.input_value() == '100'
              and tier_price.is_editable()
              and ed.locator(
                  '[data-shop-admin-price-reset]').count() == 0,
              {'value': tier_price.input_value(),
               'editable': tier_price.is_editable(),
               'resets': ed.locator(
                   '[data-shop-admin-price-reset]').count()})
        tier_price.scroll_into_view_if_needed()
        page.wait_for_timeout(120)
        screenshot(page, 'scenario-f-free-tiers-dormant-legacy.png')
        close_editor(page)

        ed = open_category(page, 'avatar')
        details = ed.locator('[data-shop-admin-saved-tariffs]')
        check('f.shop_free_avatar_saved_tiers_collapsed',
              details.count() == 1 and details.get_attribute('open') is None
              and 'Сохраненные тарифы и цены' in
              ed.locator('[data-shop-admin-tariffs-summary]').inner_text())
        details.locator('summary').click()
        page.wait_for_timeout(150)
        avatar_tier_price = ed.locator('[data-shop-tier-price]').first
        check('f.shop_free_avatar_saved_tiers_visible',
              avatar_tier_price.input_value() == '120'
              and avatar_tier_price.is_editable()
              and ed.locator(
                  '[data-shop-admin-price-reset]').count() == 0,
              {'value': avatar_tier_price.input_value(),
               'resets': ed.locator(
                   '[data-shop-admin-price-reset]').count()})
        screenshot(page, 'scenario-f-free-avatar-tiers-dormant-legacy.png')
        close_editor(page)

        # Return to paid: the same saved global values apply and remain
        # visible in the editor.
        st, paid_cfg = api(stand.base, meta, 'POST', '/__stand__/config',
                           body={'set': {'shop.payment_mode': 'services'}})
        check('f.return_paid_layer_set', st == 200, paid_cfg)
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        task_paid = overview_product(stand.base, meta, 'task',
                                     chat_id=chat_a)
        vote_paid = overview_product(stand.base, meta, 'personality_vote',
                                     chat_id=chat_a)
        image_paid = overview_product(stand.base, meta, 'image_generation',
                                      chat_id=chat_a)
        ed = open_category(page, 'task')
        return_value = ed.locator('[data-shop-admin-price]').input_value()
        return_source = ed.locator(
            '[data-shop-admin-price-source]').inner_text()
        check('f.return_to_paid_applies_saved_values',
              task_paid and task_paid.get('payment_mode') == 'paid'
              and task_paid.get('price_xtr') == 500
              and task_paid.get('saved_price_xtr') == 500
              and vote_paid and vote_paid.get('price_xtr') == 25
              and vote_paid.get('saved_price_xtr') == 25
              and image_paid and image_paid.get('price_xtr') == 55
              and image_paid.get('saved_price_xtr') == 55
              and return_value == '500'
              and 'Действует: 500 ★' in return_source
              and ed.locator('[data-shop-admin-price-reset]').count() == 0,
              {'task': task_paid, 'vote': vote_paid, 'image': image_paid,
               'value': return_value, 'source': return_source})
        close_editor(page)
        persona_return = overview_product(stand.base, meta, 'personality',
                                          chat_id=chat_a)
        avatar_return = overview_product(stand.base, meta, 'avatar',
                                         chat_id=chat_a)
        ed = open_category(page, 'personality')
        return_tier_price = ed.locator('[data-shop-tier-price]').first
        check('f.return_to_paid_tiered_applies_saved_grid',
              persona_return
              and persona_return.get('pricing_mode') == 'tiers'
              and persona_return.get('pricing_source') == 'global_product'
              and [t.get('price_xtr') for t in persona_return.get('tiers', [])]
              == [100]
              and persona_return.get('local_pricing_override') is False
              and avatar_return
              and avatar_return.get('pricing_mode') == 'tiers'
              and [t.get('price_xtr') for t in avatar_return.get('tiers', [])]
              == [120]
              and return_tier_price.input_value() == '100'
              and ed.locator(
                  '[data-shop-admin-price-reset]').count() == 0,
              {'personality': persona_return, 'avatar': avatar_return,
               'tier_value': return_tier_price.input_value()})
        close_editor(page)

        # Explicit service-level free layer also keeps the global saved paid
        # values while effective price is 0.
        st, service_free_cfg = api(
            stand.base, meta, 'POST', '/__stand__/config', body={'set': {
                'shop.products.task.payment_mode': 'free',
                'shop.products.personality_vote.payment_mode': 'free',
                'shop.products.image_generation.payment_mode': 'free',
                'shop.products.personality.payment_mode': 'free',
                'shop.products.avatar.payment_mode': 'free',
            }})
        check('f.service_free_layer_set', st == 200, service_free_cfg)
        page.reload(wait_until='load')
        wait_app(page)
        page.wait_for_selector('[data-shop-products]', timeout=20000)
        open_admin(page)
        task_sf = overview_product(stand.base, meta, 'task', chat_id=chat_a)
        vote_sf = overview_product(stand.base, meta, 'personality_vote',
                                   chat_id=chat_a)
        image_sf = overview_product(stand.base, meta, 'image_generation',
                                    chat_id=chat_a)
        ed = open_category(page, 'task')
        service_free_value = ed.locator(
            '[data-shop-admin-price]').input_value()
        service_free_source = ed.locator(
            '[data-shop-admin-price-source]').inner_text()
        check('f.service_free_dormant_saved_global',
              task_sf and task_sf.get('payment_mode') == 'free'
              and task_sf.get('price_xtr') == 0
              and task_sf.get('saved_price_xtr') == 500
              and vote_sf and vote_sf.get('payment_mode') == 'free'
              and vote_sf.get('saved_price_xtr') == 25
              and image_sf and image_sf.get('payment_mode') == 'free'
              and image_sf.get('saved_price_xtr') == 55
              and service_free_value == '500'
              and 'Действует: бесплатно' in service_free_source
              and ed.locator('[data-shop-admin-price-reset]').count() == 0,
              {'task': task_sf, 'vote': vote_sf, 'image': image_sf,
               'value': service_free_value,
               'source': service_free_source})
        close_editor(page)
        persona_sf = overview_product(stand.base, meta, 'personality',
                                      chat_id=chat_a)
        avatar_sf = overview_product(stand.base, meta, 'avatar',
                                     chat_id=chat_a)
        ed = open_category(page, 'avatar')
        details = ed.locator('[data-shop-admin-saved-tariffs]')
        details.locator('summary').click()
        page.wait_for_timeout(150)
        avatar_sf_price = ed.locator('[data-shop-tier-price]').first
        check('f.service_free_tiered_saved_global',
              persona_sf and persona_sf.get('payment_mode') == 'free'
              and persona_sf.get('pricing_source')
              == 'global_payment_mode'
              and persona_sf.get('saved_pricing_mode') == 'tiers'
              and [t.get('price_xtr') for t in persona_sf.get('tiers', [])]
              == [100]
              and persona_sf.get('local_pricing_override') is False
              and avatar_sf and avatar_sf.get('payment_mode') == 'free'
              and avatar_sf.get('pricing_source') == 'global_payment_mode'
              and avatar_sf.get('saved_pricing_mode') == 'tiers'
              and [t.get('price_xtr') for t in avatar_sf.get('tiers', [])]
              == [120]
              and avatar_sf.get('local_pricing_override') is False
              and avatar_sf_price.input_value() == '120'
              and avatar_sf_price.is_editable()
              and ed.locator('[data-shop-admin-price-reset]').count() == 0,
              {'personality': persona_sf, 'avatar': avatar_sf,
               'avatar_editor_price': avatar_sf_price.input_value()})
        close_editor(page)
        check('f.page_no_errors', not errs, errs)
        CAPTURED['scenario_f'] = {
            'task': task, 'vote': vote, 'image': image,
            'task_editor': {'value': task_value, 'source': task_source},
            'image_editor': {'value': image_value, 'source': image_source},
            'vote_editor': {'value': vote_value, 'source': vote_source},
            'task_free': task_free, 'vote_free': vote_free,
            'image_free': image_free,
            'task_editor_free': {'value': free_task_value,
                                 'source': free_task_source},
            'image_editor_free': {'value': free_image_value,
                                  'source': free_image_source},
            'vote_editor_free': {'value': free_vote_value,
                                 'source': free_vote_source},
            'task_returned_paid': task_paid,
            'task_editor_returned_paid': {'value': return_value,
                                          'source': return_source},
            'task_service_free': task_sf,
            'task_editor_service_free': {'value': service_free_value,
                                         'source': service_free_source},
            'personality_free': persona_free,
            'avatar_free': avatar_free,
            'personality_service_free': persona_sf,
            'avatar_service_free': avatar_sf,
        }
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
            scenario_e(browser)
            scenario_f(browser)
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
