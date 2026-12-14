#!/usr/bin/env python3
"""Independent oracle for SHOP-EXACT70-WEB-BU-01 r2 evidence.

Reads the raw driver JSON (Playwright + Browser Use) and asserts the exact
candidate identity and the acceptance properties.  It does not trust the
drivers' own printed summary: every assertion is recomputed from recorded
values.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[1]
EXPECTED = {
    'candidate': '5c4d86729ddad27c97e064be6534ef2963542c40',
    'candidate_tree': '82988a57d60faf7227315c468a7a7b78a4876949',
    'code_commit': 'ec74be9dba162c6e4adab0d2d8b2d309e8238bbd',
    'code_tree': '86ddb3415e822ae554284edfe5700df062193b7d',
}
EXPECTED_KEYS = {'personality', 'task', 'moderation', 'personality_vote',
                 'avatar', 'image_generation'}
EXPECTED_PRICES = {
    'personality': 'от 10 ★', 'task': 'Бесплатно', 'moderation': 'от 25 ★',
    'personality_vote': '25 ★', 'avatar': 'от 5 ★',
    'image_generation': '100 ★',
}
TABS = ['products', 'votes', 'history', 'orders', 'actions', 'finance',
        'settings']

failures = []
checks = []


def check(name, ok, detail=''):
    checks.append({'name': name, 'ok': bool(ok), 'detail': detail})
    if not ok:
        failures.append({'name': name, 'detail': detail})


def load(path):
    return json.loads((E / 'json' / path).read_text(encoding='utf-8'))


def member_assert(prefix, runs):
    check(prefix + ': run count == 8', len(runs) == 8, 'runs=%d' % len(runs))
    for r in runs:
        tag = '%s-%s-%s' % (prefix, r.get('surface', r.get('tag')), r.get('width'))
        sf = r['storefront']
        check(tag + ': 6 cards', sf['count'] == 6)
        check(tag + ': product keys', {c['key'] for c in sf['cards']} == EXPECTED_KEYS)
        check(tag + ': prices', {c['key']: c['price'] for c in sf['cards']} == EXPECTED_PRICES,
              json.dumps({c['key']: c['price'] for c in sf['cards']}, ensure_ascii=False))
        check(tag + ': no shop error', not sf.get('shopError'), sf.get('shopError'))
        check(tag + ': modal opened before Esc', r.get('esc_modal_before') is True)
        check(tag + ': Escape closes checkout', r.get('esc_closed') is True)
        check(tag + ': X opens then closes', r.get('x_modal_before') is True and r.get('x_closed') is True)
        check(tag + ': backdrop opens then closes', r.get('overlay_modal_before') is True and r.get('overlay_closed') is True)
        check(tag + ': Отмена opens then closes', r.get('cancel_modal_before') is True and r.get('cancel_closed') is True)
        check(tag + ': Escape without modal keeps storefront', r.get('esc_without_modal_keeps_storefront') is True)
        av = r.get('avatar_modal') or {}
        check(tag + ': avatar confirm disabled', av.get('confirmDisabled') is True)
        check(tag + ': avatar no file input', av.get('fileInput') is False and av.get('inputCount') == 0)
        task = (r.get('task_modal') or {}).get('summary') or ''
        check(tag + ': task modal free', 'Бесплатно' in task and 'В выбранном чате' in task, task)
        pers = (r.get('personality_modal') or {}).get('summary') or ''
        check(tag + ': personality paid 1h/10', '1 час' in pers and '1 ч.' in pers and '10 ★' in pers, pers)
        check(tag + ': no boot toasts', [t['text'] for t in r.get('bootToasts') or []] == [])
        check(tag + ': no new toasts', [t['text'] for t in r.get('newToasts') or []] == [])
        check(tag + ': no shop non-200', not r.get('shopNon200'), json.dumps(r.get('shopNon200')))
        check(tag + ': no horizontal overflow',
              (r.get('docScrollWidth') or 0) <= (r.get('innerWidth') or 0))
        modal_final = r.get('modalOpenFinal')
        if modal_final is None:
            modal_final = (r.get('final') or {}).get('modalOpen')
        check(tag + ': modal closed at end', modal_final is False)
        if r.get('width') in (320, 390) and r.get('surface', r.get('tag')) in ('main', 'compact'):
            re_ = r.get('repeated_esc') or {}
            check(tag + ': intake preview visible', re_.get('preview_visible') is True)
            check(tag + ': durable session bound', re_.get('session_id_present') is True)
            check(tag + ': two rapid Escapes close checkout',
                  re_.get('opened') is True and re_.get('closed_after_double_esc') is True)
            check(tag + ': exactly one cancel request', re_.get('cancels_after_double_esc') == 1,
                  'cancels=%r' % re_.get('cancels_after_double_esc'))
            check(tag + ': no duplicate cancel after idle Esc',
                  re_.get('cancels_after_idle_esc') == 1,
                  'cancels=%r' % re_.get('cancels_after_idle_esc'))
            check(tag + ': storefront intact after cancel', re_.get('storefront_intact') is True)


def owner_assert(rec):
    check('owner: admin opened', rec.get('adminOpened') is True)
    check('owner: 6 storefront cards', rec['storefront']['count'] == 6)
    check('owner: boot toasts empty', [t['text'] for t in rec.get('bootToasts') or []] == [])
    check('owner: new toasts empty', [t['text'] for t in rec.get('newToasts') or []] == [])
    check('owner: no horizontal overflow',
          (rec.get('docScrollWidth') or 0) <= (rec.get('innerWidth') or 0))
    check('owner: seven admin tabs', set(rec['tabs']) == set(TABS))
    for key in TABS:
        tab = rec['tabs'][key]
        overflow = tab.get('overflow')
        if overflow is None:
            overflow = (tab.get('docScrollWidth') or 0) > (tab.get('innerWidth') or 0)
        check('owner tab %s: content' % key, tab['contentPresent'] is True)
        check('owner tab %s: one active tab' % key, tab['activeTabs'] == [key], str(tab['activeTabs']))
        check('owner tab %s: no overflow' % key, overflow is False)
    rows = {r[0]: r for r in rec.get('products') or []}
    check('owner products: all six', set(rows) == EXPECTED_KEYS, str(set(rows)))
    check('owner product prices',
          {k: v[1] for k, v in rows.items()} == {
              'personality': '10–50 ★ · 3 тарифа',
              'personality_vote': '25 ★',
              'task': '0 ★ — бесплатно',
              'moderation': '25–100 ★ · 2 тарифа',
              'avatar': '5–15 ★ · 2 тарифа',
              'image_generation': '100 ★'})
    check('owner: orders honest empty', rec.get('ordersEmpty') is True)
    check('owner: votes honest unavailable', rec.get('votesEmpty') is False)
    timers = rec.get('settingsTimers') or {}
    check('owner: timers editor real', timers.get('editorPresent') is True and timers.get('readonly') is False and (timers.get('rows') or 0) >= 5,
          json.dumps(timers, ensure_ascii=False))
    eb = rec.get('editorBefore') or {}
    check('owner: editor opens enabled', eb.get('open') is True and eb.get('enabled') is True, json.dumps(eb, ensure_ascii=False))
    check('owner: toggle disables', rec.get('toggledOff') in (False,), str(rec.get('toggledOff')))
    check('owner: save becomes enabled', rec.get('saveDisabled') is False)
    a_s = rec.get('afterSave') or {}
    check('owner: save closes editor', a_s.get('editorOpen') is False)
    check('owner: save notice', 'Настройки сохранены' in (a_s.get('notice') or ''), a_s.get('notice'))
    check('owner: saved row disabled', 'Выключен' in (a_s.get('rowStates') or ''), a_s.get('rowStates'))
    er = rec.get('editorReopened') or {}
    check('owner: reopen persists disabled', er.get('open') is True and er.get('enabled') is False, json.dumps(er, ensure_ascii=False))
    ar = rec.get('afterRestore') or {}
    check('owner: restore notice', 'Настройки сохранены' in (ar.get('notice') or ''), ar.get('notice'))
    check('owner: restored row enabled', 'Включён' in (ar.get('rowStates') or ''), ar.get('rowStates'))
    # Only client-side AbortError is allowed among shop calls; no real 4xx/5xx.
    bad = [c for c in rec.get('shopNon200') or []
           if not (c.get('status') == 'ERR' and c.get('err') == 'AbortError')]
    check('owner: no real shop 4xx/5xx', not bad, json.dumps(bad))


def member_owner320(rec):
    check('owner320: admin opened', rec.get('adminOpened') is True)
    check('owner320: seven tabs', set(rec['tabs']) == set(TABS))
    for key, tab in rec['tabs'].items():
        check('owner320 tab %s: content/one active/no overflow' % key,
              tab['contentPresent'] and tab['activeTabs'] == [key]
              and tab['docScrollWidth'] <= tab['innerWidth'],
              json.dumps(tab, ensure_ascii=False))
    check('owner320: no toasts', rec.get('toasts') == [])
    sr = rec.get('statusRow') or {}
    check('owner320: settings status row not clipped',
          sr.get('scrollWidth') == sr.get('clientWidth'), json.dumps(sr, ensure_ascii=False))


def normalize_owner_pw(rec):
    tabs = {}
    for key, v in rec['tabs'].items():
        tabs[key] = {
            'contentPresent': v['contentPresent'],
            'activeTabs': v['activeTabs'],
            'overflow': (v.get('docScrollWidth') or 0) > (v.get('innerWidth') or 0),
            'error': v.get('adminError') or v.get('ordersError')
                     or v.get('votesError') or v.get('timersError'),
        }
    return {
        'adminOpened': rec.get('adminOpened'),
        'storefront': rec.get('storefront'),
        'bootToasts': rec.get('bootToasts'),
        'newToasts': rec.get('newToasts'),
        'docScrollWidth': rec.get('docScrollWidth'),
        'innerWidth': rec.get('innerWidth'),
        'tabs': tabs,
        'products': [(r['key'], r['price'], r['states']) for r in
                     rec['tabs']['products'].get('rows') or []],
        'ordersEmpty': rec['tabs']['orders'].get('empty'),
        'votesEmpty': rec['tabs']['votes'].get('empty'),
        'settingsTimers': rec['tabs']['settings'].get('timers'),
        'editorBefore': rec.get('editor_before'),
        'toggledOff': rec.get('editor_toggled_off'),
        'saveDisabled': rec.get('saveDisabled'),
        'afterSave': rec.get('after_save'),
        'editorReopened': rec.get('editor_reopened'),
        'afterRestore': rec.get('after_restore'),
        'shopNon200': rec.get('shopNon200'),
    }


def main() -> int:
    pw = load('playwright-run.json')
    bu_a = load('bu-member-run-a.json')
    bu_b = load('bu-member-run-b.json')
    bu_owner = load('bu-owner-run.json')
    pw_owner320 = load('playwright-owner-320.json')
    served = load('served-files-verify.json')

    for key, want in EXPECTED.items():
        got = pw.get(key)
        check('identity %s' % key, got == want, 'got=%r want=%r' % (got, want))
    check('identity: served verification commit', served.get('candidate') == EXPECTED['candidate'])
    check('identity: served files all match', served.get('all_match') is True)
    check('identity: product version', served.get('app_version') == '2.58.347', served.get('app_version'))
    app_js = next((r for r in served['results'] if r['path'] == 'web/app.js'), {})
    check('identity: served app.js byte-equal candidate',
          app_js.get('match') is True, json.dumps(app_js))

    member_assert('pw', pw['member_runs'])
    owner_assert(normalize_owner_pw(pw['owner']))

    bu_runs = []
    for rec_ in (bu_a, bu_b):
        for r in rec_['runs']:
            r['surface'] = r['tag']
            bu_runs.append(r)
        check('bu identity candidate', rec_['candidate'] == EXPECTED['candidate'])
    member_assert('bu', bu_runs)
    check('bu owner identity', bu_owner.get('candidate') == EXPECTED['candidate'])
    owner_assert({
        'adminOpened': bu_owner.get('adminOpened'),
        'storefront': bu_owner.get('storefront'),
        'bootToasts': bu_owner.get('bootToasts'),
        'newToasts': bu_owner.get('final', {}).get('toastLog', [])[len(bu_owner.get('bootToasts') or []):],
        'docScrollWidth': bu_owner.get('final', {}).get('docScrollWidth'),
        'innerWidth': bu_owner.get('final', {}).get('innerWidth'),
        'tabs': {k: {'contentPresent': v['state']['contentPresent'],
                     'activeTabs': v['state']['activeTabs'],
                     'overflow': (v['state']['docScrollWidth'] or 0) > (v['state']['innerWidth'] or 0),
                     'error': v['state'].get('adminError') or v['state'].get('ordersError')
                              or v['state'].get('votesError') or v['state'].get('timersError')}
                 for k, v in (bu_owner.get('tabs') or {}).items()},
        'products': [(r['key'], r['price'], r['states']) for r in
                     ((bu_owner.get('tabs') or {}).get('products', {}).get('rows') or [])],
        'ordersEmpty': ((bu_owner.get('tabs') or {}).get('orders', {}) or {}).get('empty'),
        'votesEmpty': ((bu_owner.get('tabs') or {}).get('votes', {}) or {}).get('empty'),
        'settingsTimers': ((bu_owner.get('tabs') or {}).get('settings', {}) or {}).get('timers'),
        'editorBefore': bu_owner.get('editor_before'),
        'toggledOff': bu_owner.get('editor_toggled'),
        'saveDisabled': bu_owner.get('saveDisabled'),
        'afterSave': bu_owner.get('after_save'),
        'editorReopened': bu_owner.get('editor_reopened'),
        'afterRestore': bu_owner.get('after_restore'),
        'shopNon200': bu_owner.get('shopNon200'),
    })
    member_owner320(pw_owner320)

    # Prior exact-70 evidence had no boot toast; both drivers must agree.
    all_toasts = ([t['text'] for r in pw['member_runs'] for t in r['bootToasts']]
                  + [t['text'] for r in bu_runs for t in r['bootToasts']]
                  + [t['text'] for t in pw['owner']['bootToasts']]
                  + [t['text'] for t in bu_owner.get('bootToasts') or []])
    check('all runs: zero boot toasts', all_toasts == [], json.dumps(all_toasts, ensure_ascii=False))
    all_shop_bad = ([c for r in pw['member_runs'] for c in r['shopNon200']]
                    + [c for r in bu_runs for c in r['shopNon200']]
                    + [c for c in pw['owner']['shopNon200']
                       if not (c.get('status') == 'ERR' and c.get('err') == 'AbortError')])
    check('all runs: no shop 403/503/4xx/5xx', all_shop_bad == [], json.dumps(all_shop_bad, ensure_ascii=False))

    verdict = {'ok': not failures, 'checks_total': len(checks),
               'checks_passed': len(checks) - len(failures),
               'failures': failures, 'checks': checks}
    (E / 'json' / 'verdict.json').write_text(
        json.dumps(verdict, ensure_ascii=False, indent=2), encoding='utf-8')
    for c in checks:
        print(('PASS ' if c['ok'] else 'FAIL ') + c['name'] + ((' :: ' + c['detail']) if (not c['ok'] and c['detail']) else ''))
    print('CHECKS %d/%d PASS' % (verdict['checks_passed'], verdict['checks_total']))
    if failures:
        print('VERDICT FAIL')
        return 1
    print('VERDICT PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
