"""P0 corrective verification: GET state, permanent ban once if needed, GET verify.
Reads API_TOKEN from production .env; never prints token/credentials."""
import datetime
import json
import pathlib
import re
import time
import urllib.parse
import urllib.request

ENV_PATH = pathlib.Path('/var/www/admin_bot/.env')
CHAT_ID = -1002661910336
TARGET_USER_ID = 479167456
TARGET_USERNAME = 'ghostsofm3'


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')


def load_token():
    env = {}
    for line in ENV_PATH.read_text(errors='replace').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    token = env.get('API_TOKEN')
    if not token:
        raise SystemExit('API_TOKEN missing from .env')
    return token


TOKEN = load_token()
BASE = 'https://api.telegram.org/bot' + TOKEN + '/'


def sanitize(value):
    text = str(value)
    return text.replace(TOKEN, '<TOKEN_REDACTED>')


def call(method, params=None, http_method='GET'):
    params = params or {}
    started = utc_now()
    if http_method == 'GET':
        url = BASE + method + ('?' + urllib.parse.urlencode(params) if params else '')
        req = urllib.request.Request(url, method='GET')
    else:
        url = BASE + method
        data = urllib.parse.urlencode(params).encode()
        req = urllib.request.Request(url, data=data, method='POST')
    rec = {
        'at_utc': started,
        'method': method,
        'telegram_api_http_method': http_method,
        'http_status': None,
        'ok': None,
        'response': None,
    }
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            rec['http_status'] = resp.status
            body = json.loads(resp.read().decode())
            rec['ok'] = body.get('ok')
            rec['response'] = body
            return rec
    except Exception as exc:
        rec['ok'] = False
        rec['exception'] = type(exc).__name__
        rec['exception_detail'] = sanitize(exc)
        if getattr(exc, 'read', None):
            try:
                rec['error_body'] = sanitize(exc.read().decode())
            except Exception:
                pass
        return rec


def summarize_member(rec):
    response = rec.get('response') or {}
    result = response.get('result') if isinstance(response, dict) else None
    if not isinstance(result, dict):
        return {'available': False, 'raw_result': result}
    user = result.get('user') or {}
    status = result.get('status')
    until_date = result.get('until_date')
    if status in ('kicked', 'banned'):
        tg_class = 'ChatMemberBanned'
        permanent = until_date == 0
        temporary = isinstance(until_date, int) and until_date > 0
    elif status == 'left':
        tg_class = 'ChatMemberLeft'
        permanent = False
        temporary = False
    elif status == 'restricted':
        tg_class = 'ChatMemberRestricted'
        permanent = False
        temporary = isinstance(until_date, int) and until_date > 0
    elif status == 'member':
        tg_class = 'ChatMemberMember'
        permanent = False
        temporary = False
    elif status == 'administrator':
        tg_class = 'ChatMemberAdministrator'
        permanent = False
        temporary = False
    elif status == 'creator':
        tg_class = 'ChatMemberOwner'
        permanent = False
        temporary = False
    else:
        tg_class = 'Unknown'
        permanent = False
        temporary = False
    return {
        'available': True,
        'telegram_class': tg_class,
        'status_raw': status,
        'until_date': until_date,
        'is_member_raw': result.get('is_member'),
        'is_member_key_present': 'is_member' in result,
        'user_id': user.get('id'),
        'username': user.get('username'),
        'is_bot': user.get('is_bot'),
        'permanent_indefinite_banned': bool(permanent),
        'temporary_restriction': bool(temporary),
        'raw_result': result,
    }


out = {
    'captured_started_utc': utc_now(),
    'product': '192.255.209.205:/var/www/admin_bot deployed 2.58.352 commit a061aacd43d5',
    'authorized_scope': {
        'chat_id': CHAT_ID,
        'target_user_id': TARGET_USER_ID,
        'target_username_identity_check_only': TARGET_USERNAME,
        'vote_id': '235506abaff844579b648dc51417decb',
        'order_id': 'ad403a76eb6b7b47a2e2425df4504098',
        'owner_authorized_corrective_permanent_ban': True,
    },
    'calls': [],
}

# 1. GET identity/chat/admin rights
me = call('getMe')
out['getMe'] = {
    'http_status': me['http_status'], 'ok': me['ok'],
    'id': (me.get('response') or {}).get('result', {}).get('id'),
    'is_bot': (me.get('response') or {}).get('result', {}).get('is_bot'),
    'username': (me.get('response') or {}).get('result', {}).get('username'),
}
out['calls'].append({'method': 'getMe', 'http_method': 'GET', 'at_utc': me['at_utc'],
                     'http_status': me['http_status'], 'ok': me['ok'],
                     'result_summary': out['getMe']})

chat = call('getChat', {'chat_id': CHAT_ID})
chat_res = (chat.get('response') or {}).get('result') or {}
out['getChat'] = {
    'http_status': chat['http_status'], 'ok': chat['ok'],
    'id': chat_res.get('id'), 'title': chat_res.get('title'), 'type': chat_res.get('type'),
    'permissions': chat_res.get('permissions'),
}
out['calls'].append({'method': 'getChat', 'http_method': 'GET', 'at_utc': chat['at_utc'],
                     'http_status': chat['http_status'], 'ok': chat['ok'],
                     'result_summary': {'id': out['getChat']['id'], 'title': out['getChat']['title'],
                                        'type': out['getChat']['type']}})

admins = call('getChatAdministrators', {'chat_id': CHAT_ID})
bot_admin = None
if admins.get('ok') and isinstance(admins.get('response'), dict):
    for m in admins['response'].get('result') or []:
        if (m.get('user') or {}).get('id') == out['getMe']['id']:
            bot_admin = {
                'status': m.get('status'),
                'can_restrict_members': m.get('can_restrict_members'),
                'can_delete_messages': m.get('can_delete_messages'),
                'user_id': out['getMe']['id'],
                'username': (m.get('user') or {}).get('username'),
            }
            break
out['bot_admin_rights'] = bot_admin or {'found': False}
out['calls'].append({'method': 'getChatAdministrators', 'http_method': 'GET', 'at_utc': admins['at_utc'],
                     'http_status': admins['http_status'], 'ok': admins['ok'],
                     'bot_admin_rights': out['bot_admin_rights']})

# 2. PRE state
pre = call('getChatMember', {'chat_id': CHAT_ID, 'user_id': TARGET_USER_ID})
pre_sum = summarize_member(pre)
out['pre_state'] = pre_sum
out['pre_state_captured_utc'] = pre['at_utc']
out['calls'].append({'method': 'getChatMember', 'http_method': 'GET', 'at_utc': pre['at_utc'],
                     'http_status': pre['http_status'], 'ok': pre['ok'], 'phase': 'pre',
                     'status_raw': pre_sum.get('status_raw'), 'until_date': pre_sum.get('until_date'),
                     'telegram_class': pre_sum.get('telegram_class')})

# Guard: identity must match authorized target
identity_ok = (
    out['getMe']['ok'] is True and out['getMe']['id'] == 8802473181
    and out['getChat']['ok'] is True and out['getChat']['id'] == CHAT_ID
    and out['getChat']['type'] == 'supergroup'
    and pre_sum.get('available') is True
    and pre_sum.get('user_id') == TARGET_USER_ID
    and isinstance(pre_sum.get('username'), str)
    and pre_sum['username'].lower() == TARGET_USERNAME.lower()
    and bot_admin is not None and bot_admin.get('status') == 'administrator'
    and bot_admin.get('can_restrict_members') is True
)
out['identity_and_authority_checks'] = {
    'identity_ok': identity_ok,
    'bot_id_matches': out['getMe'].get('id') == 8802473181,
    'chat_matches': out['getChat'].get('id') == CHAT_ID and out['getChat'].get('type') == 'supergroup',
    'target_user_matches': pre_sum.get('user_id') == TARGET_USER_ID,
    'target_username_matches_case_insensitive': (isinstance(pre_sum.get('username'), str) and pre_sum['username'].lower() == TARGET_USERNAME.lower()),
    'bot_admin_can_restrict_members': bool(bot_admin and bot_admin.get('can_restrict_members') is True),
}

if not identity_ok:
    out['action'] = {'performed': False, 'reason': 'identity_or_authority_guard_failed'}
elif pre_sum.get('permanent_indefinite_banned'):
    out['action'] = {'performed': False, 'reason': 'already_permanent_ban_confirmed_before_mutation'}
else:
    act = call('banChatMember', {
        'chat_id': CHAT_ID,
        'user_id': TARGET_USER_ID,
        'revoke_messages': 'false',
    }, http_method='POST')
    result = act.get('response', {}).get('result') if isinstance(act.get('response'), dict) else None
    out['action'] = {
        'performed': True,
        'method': 'banChatMember',
        'telegram_api_http_method': 'POST',
        'called_at_utc': act['at_utc'],
        'http_status': act['http_status'],
        'ok': act['ok'],
        'result_raw': result,
        'parameters_supplied': {
            'chat_id': CHAT_ID,
            'user_id': TARGET_USER_ID,
            'revoke_messages': False,
            'until_date_parameter_supplied': False,
            'until_date_semantics': 'Bot API: omitted until_date = permanent/forever ban',
        },
        'description': (act.get('response') or {}).get('description') if isinstance(act.get('response'), dict) else None,
        'error_code': (act.get('response') or {}).get('error_code') if isinstance(act.get('response'), dict) else None,
    }
    out['calls'].append({'method': 'banChatMember', 'http_method': 'POST', 'at_utc': act['at_utc'],
                         'http_status': act['http_status'], 'ok': act['ok'],
                         'parameters_supplied': out['action']['parameters_supplied'],
                         'result_raw': result})
    time.sleep(1.0)
    post1 = call('getChatMember', {'chat_id': CHAT_ID, 'user_id': TARGET_USER_ID})
    post1_sum = summarize_member(post1)
    out['post_state_immediate'] = post1_sum
    out['post_state_immediate_captured_utc'] = post1['at_utc']
    out['calls'].append({'method': 'getChatMember', 'http_method': 'GET', 'at_utc': post1['at_utc'],
                         'http_status': post1['http_status'], 'ok': post1['ok'], 'phase': 'post_immediate',
                         'status_raw': post1_sum.get('status_raw'),
                         'until_date': post1_sum.get('until_date'),
                         'telegram_class': post1_sum.get('telegram_class')})
    time.sleep(5.0)
    post2 = call('getChatMember', {'chat_id': CHAT_ID, 'user_id': TARGET_USER_ID})
    post2_sum = summarize_member(post2)
    out['post_state_recheck'] = post2_sum
    out['post_state_recheck_captured_utc'] = post2['at_utc']
    out['calls'].append({'method': 'getChatMember', 'http_method': 'GET', 'at_utc': post2['at_utc'],
                         'http_status': post2['http_status'], 'ok': post2['ok'], 'phase': 'post_recheck',
                         'status_raw': post2_sum.get('status_raw'),
                         'until_date': post2_sum.get('until_date'),
                         'telegram_class': post2_sum.get('telegram_class')})

out['captured_finished_utc'] = utc_now()
print(json.dumps(out, ensure_ascii=False, indent=2))
