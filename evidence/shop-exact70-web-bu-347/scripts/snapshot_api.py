#!/usr/bin/env python3
"""Read-only API snapshot of the isolated stand (independent oracle data)."""
import json
import urllib.request
from pathlib import Path

E = Path('/workspace/adminbot/evidence/shop-exact70-web-bu-347')
META = json.load(open('/scratch/shop-exact70-web-bu-347/run/executor_meta.json'))
BASE = 'http://127.0.0.1:47951'
CHAT = str(META['chat_id'])


def get(path, init_data):
    req = urllib.request.Request(BASE + path, headers={
        'X-Telegram-Init-Data': init_data,
        'X-Chat-Id': CHAT,
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return {'path': path, 'status': resp.status,
                    'body': json.loads(resp.read().decode())}
    except urllib.error.HTTPError as exc:
        return {'path': path, 'status': exc.code,
                'body': exc.read().decode()[:2000]}
    except Exception as exc:            # noqa: BLE001
        return {'path': path, 'status': 'ERR', 'error': repr(exc)}


out = {}
for role, init in (('member', META['init_data_member']),
                   ('owner', META['init_data_owner'])):
    out[role] = {
        'catalog': get('/api/shop/catalog', init),
        'orders': get('/api/shop/orders', init),
        'balance': get('/api/shop/balance', init),
    }
    if role == 'owner':
        out[role]['admin_overview'] = get('/api/shop/admin/overview', init)
        out[role]['admin_orders'] = get('/api/shop/admin/orders', init)
        out[role]['config_keys_status'] = get('/api/config/keys/status', init)

req = urllib.request.Request(BASE + '/__executor__/state')
with urllib.request.urlopen(req, timeout=30) as resp:
    out['executor_state'] = {'status': resp.status,
                             'body': json.loads(resp.read().decode())}

(E / 'json' / 'api-snapshot.json').write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')

member = out['member']['catalog']['body']
print('member catalog status', out['member']['catalog']['status'])
for p in member['products']:
    print(p['key'], p.get('storefront_price_label'), p.get('price_label'),
          p.get('price_xtr'), p.get('pricing_mode'),
          p.get('availability', {}).get('state'))
print('owner overview status', out['owner']['admin_overview']['status'])
ov = out['owner']['admin_overview']['body']
for p in ov.get('products', []):
    print('admin', p['key'], p.get('price_label'), p.get('pricing_mode'),
          p.get('enabled'))
print('admin orders status', out['owner']['admin_orders']['status'],
      out['owner']['admin_orders']['body'])
print('config keys status', out['owner']['config_keys_status']['status'])
print('executor orders', len(out['executor_state']['body'].get('orders', [])))
