"""P0-3 (25.12.2026) — единый контракт секретов: маска, проверка, отзыв.

Точечные проверки нового общего поведения без внешних сетей/Telegram:
  * короткий/маскированный секрет не раскрывается через last4;
  * сохранённый глобальный секрет возвращает только маску, не сырое значение;
  * проверка ключа чата тестирует черновик/сохранённый ключ без записи,
    привязана к своему чату и основному получателю ответов;
  * смена адреса прокси не переносит прежние логин/пароль новому хосту,
    а очистка domain/port для перехода на URL не требует повторного ввода.
"""
import pytest

from services import secret_mask
from services import youtube_transcript_engine as youtube
from web.api import routes
from tests.test_webapp_api import (  # noqa: F401 — fixture используется pytest
    ADMIN_ID, USER_ID, _dmh, _hdr, client,
)


def test_secret_tail_never_reproduces_short_or_masked_value():
    assert secret_mask.secret_tail('abc') is None
    assert secret_mask.secret_tail('abcd') is None
    assert secret_mask.secret_tail('abcde') == 'bcde'
    assert secret_mask.secret_tail('\u2022' * 12) is None
    assert secret_mask.secret_tail('') is None
    assert secret_mask.secret_tail('abcd1234') == '1234'


def test_global_secret_save_and_get_only_expose_mask(client):
    resp = client.post(
        '/api/config', headers=_hdr(ADMIN_ID),
        json={'items': [{'key': 'keys.tavily_api_key',
                         'value': 'tvly-secret-9876'}]})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body['secret_states']['keys.tavily_api_key'] == {
        'configured': True, 'last4': '9876'}
    assert 'tvly-secret-9876' not in resp.text
    cfg = client.get('/api/config', headers=_hdr(ADMIN_ID)).json()
    item = {i['key']: i for i in cfg['items']}['keys.tavily_api_key']
    assert item['secret'] is True
    assert item['value'] == {'configured': True, 'last4': '9876'}
    assert 'tvly-secret-9876' not in str(cfg)
    cleared = client.post(
        '/api/config', headers=_hdr(ADMIN_ID),
        json={'items': [{'key': 'keys.tavily_api_key', 'value': ''}]})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()['secret_states']['keys.tavily_api_key'] == {
        'configured': False, 'last4': None}


def test_chat_key_probe_uses_draft_without_saving_and_hides_secret(
        client, monkeypatch):
    routes.reset_llm_test_rate_limit()
    client.cache._settings['models.llm_base_url'] = 'https://provider.invalid/v1'
    client.cache._settings['models.llm_model_name'] = 'local-model'
    calls = []

    async def fake_probe(base, key, model, **kwargs):
        calls.append((base, key, model, kwargs))
        return {'ok': True, 'status': 'ok', 'http_status': 200,
                'latency_ms': 7, 'user_message': 'Доступна',
                'checked_at': '2026-12-25T10:00:00+00:00'}

    monkeypatch.setattr('services.llm_probe.probe_openai', fake_probe)
    resp = client.post(
        '/api/config/keys/own/test', headers=_dmh(USER_ID),
        json={'key_name': 'keys.llm_api_key', 'scope': 'chat',
              'value': 'draft-secret-1234'})
    assert resp.status_code == 200, resp.text
    assert resp.json()['ok'] is True
    assert calls and calls[0][1] == 'draft-secret-1234'
    assert calls[0][3].get('slot') == 'answers.primary'
    assert 'draft-secret-1234' not in resp.text
    # Проверка черновика ничего не записала в собственные ключи чата.
    assert client.get('/api/config/keys/own',
                      headers=_dmh(USER_ID)).json() == {'keys': []}


def test_chat_key_probe_saved_key_is_bound_to_recipient(
        client, monkeypatch):
    routes.reset_llm_test_rate_limit()
    client.cache._settings['models.llm_base_url'] = 'https://provider.invalid/v1'
    client.cache._settings['models.llm_model_name'] = 'local-model'
    seen = []

    async def fake_get(pg, chat_id, key_name, *, strict=False, base_url=None):
        seen.append((chat_id, key_name, base_url))
        return 'saved-chat-key-5678'

    async def fake_probe(base, key, model, **kwargs):
        seen.append(('probe', key))
        return {'ok': False, 'status': 'auth_error',
                'error_category': 'auth', 'user_message': 'Ошибка авторизации'}

    monkeypatch.setattr(routes.chat_keys, 'get_chat_key', fake_get)
    monkeypatch.setattr('services.llm_probe.probe_openai', fake_probe)
    resp = client.post(
        '/api/config/keys/own/test', headers=_dmh(USER_ID),
        json={'key_name': 'keys.llm_api_key', 'scope': 'chat', 'value': ''})
    assert resp.status_code == 200, resp.text
    assert seen[0] == (USER_ID, 'keys.llm_api_key',
                       'https://provider.invalid/v1')
    assert seen[-1] == ('probe', 'saved-chat-key-5678')
    assert resp.json()['error_category'] == 'auth'
    assert 'saved-chat-key-5678' not in resp.text

    async def changed(*args, **kwargs):
        raise routes.chat_keys.RecipientChanged(
            'Сервер изменился. Введите ключ чата для нового сервера.')

    monkeypatch.setattr(routes.chat_keys, 'get_chat_key', changed)
    denied = client.post(
        '/api/config/keys/own/test', headers=_dmh(USER_ID),
        json={'key_name': 'keys.llm_api_key', 'scope': 'chat', 'value': ''})
    assert denied.status_code == 422
    assert 'Сервер изменился' in denied.text


def test_chat_key_probe_access_and_validation(client):
    routes.reset_llm_test_rate_limit()
    # Чужой ЛС недоступен даже глобальному администратору.
    foreign = client.post(
        '/api/config/keys/own/test',
        headers={**_hdr(ADMIN_ID), 'X-Chat-Id': str(USER_ID)},
        json={'key_name': 'keys.llm_api_key', 'scope': 'chat',
              'value': 'draft-secret'})
    assert foreign.status_code == 403
    # Маска не принимается как ключ.
    masked = client.post(
        '/api/config/keys/own/test', headers=_dmh(USER_ID),
        json={'key_name': 'keys.llm_api_key', 'scope': 'chat',
              'value': '\u2022' * 12 + '1234'})
    assert masked.status_code == 422
    # Пустой ввод без сохранённого ключа проверять нечего.
    empty = client.post(
        '/api/config/keys/own/test', headers=_dmh(USER_ID),
        json={'key_name': 'keys.llm_api_key', 'scope': 'chat',
              'value': ''})
    assert empty.status_code == 422
    # Global-режим не тестируется через персональный ключ чата.
    global_scope = client.post(
        '/api/config/keys/own/test', headers=_dmh(USER_ID),
        json={'key_name': 'keys.llm_api_key', 'scope': 'global',
              'value': 'draft-secret'})
    assert global_scope.status_code == 422
    # Пустое значение ключа чата не сохраняется.
    empty_put = client.put(
        '/api/config/keys/own', headers=_dmh(USER_ID),
        json={'key_name': 'keys.llm_api_key', 'scope': 'chat',
              'value': '   '})
    assert empty_put.status_code == 422


def test_youtube_proxy_does_not_carry_credentials_to_new_host():
    keys = youtube.PROXY_FIELDS
    username, password, domain, port, url, cookies = keys
    current = {
        username: 'old-user', password: 'old-password',
        domain: 'proxy-a.example', port: '8080', url: '', cookies: '',
    }

    def read(key, default=None):
        return current.get(key, default)

    with pytest.raises(ValueError):
        youtube.proxy_settings({domain: 'proxy-b.example'}, read=read)
    with pytest.raises(ValueError):
        youtube.proxy_settings({port: '9090'}, read=read)
    same = youtube.proxy_settings({cookies: '/tmp/cookies.txt'}, read=read)
    assert same[username] == 'old-user' and same[cookies] == '/tmp/cookies.txt'
    new_auth = youtube.proxy_settings({
        domain: 'proxy-b.example', port: '9090',
        username: 'new-user', password: 'new-password',
    }, read=read)
    assert new_auth[username] == 'new-user'
    assert new_auth[password] == 'new-password'
    # Переход на URL-прокси: старые domain/port очищены — вводить заново
    # прежние логин/пароль не нужно (они не поедут на новый сервер).
    url_switch = youtube.proxy_settings({
        domain: '', port: '', url: 'http://new-proxy.example:3128',
    }, read=read)
    assert url_switch[url] == 'http://new-proxy.example:3128'
    assert url_switch[domain] == '' and url_switch[port] == ''
    # Два конфликтующих способа задания прокси одновременно запрещены.
    with pytest.raises(ValueError):
        youtube.proxy_settings({url: 'http://other.example:3128'}, read=read)
