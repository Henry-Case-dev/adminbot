import datetime, json, pathlib, re, urllib.parse, urllib.request
env={}
for line in pathlib.Path('/var/www/admin_bot/.env').read_text(errors='replace').splitlines():
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,v=line.split('=',1); env[k.strip()]=v.strip().strip('"').strip("'")
token=env['API_TOKEN']; base='https://api.telegram.org/bot'+token+'/'
def get(method, params):
    url=base+method+'?'+urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method='GET'), timeout=20) as r:
            return r.status, json.loads(r.read().decode())
    except Exception as e:
        return None, {'exception': type(e).__name__, 'detail': re.sub(re.escape(token),'<TOKEN>',str(e))}
st, body = get('getChatMember', {'chat_id':-1002661910336,'user_id':479167456})
res=(body.get('result') or {}) if isinstance(body,dict) else {}
status=res.get('status'); until=res.get('until_date')
tg_class={'left':'ChatMemberLeft','member':'ChatMemberMember','kicked':'ChatMemberBanned','banned':'ChatMemberBanned','restricted':'ChatMemberRestricted','administrator':'ChatMemberAdministrator','creator':'ChatMemberOwner'}.get(status,status)
out={
 'captured_at_utc': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ'),
 'method':'getChatMember','telegram_api_http_method':'GET','params':{'chat_id':-1002661910336,'user_id':479167456},
 'http_status':st,'ok':body.get('ok') if isinstance(body,dict) else None,
 'raw_response': body,
 'derived': {
   'telegram_class': tg_class,
   'status_raw': status,
   'until_date': until,
   'is_member_raw': res.get('is_member'),
   'is_member_key_present': 'is_member' in res,
   'user_id': (res.get('user') or {}).get('id'),
   'username': (res.get('user') or {}).get('username'),
   'permanent_indefinite_banned': bool(status in ('kicked','banned') and until == 0),
 }
}
print(json.dumps(out, ensure_ascii=False, indent=2))
