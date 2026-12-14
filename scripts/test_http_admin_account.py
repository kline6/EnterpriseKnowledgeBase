"""Exercise authenticated personal actions on loopback only, without static files or live data.

Run: .venv/Scripts/python.exe -B scripts/test_http_admin_account.py
"""
import json
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import test_http_admin as qa


def exercise(port, username, password):
    from common.utils.rsa_util import encrypt

    session = {}
    calls = 0

    def api(route, payload=None, method='GET'):
        nonlocal calls
        headers = session.copy()
        body = None
        if payload is not None:
            headers['Content-Type'] = 'application/json'
            body = json.dumps(payload).encode()
            method = 'POST'
        status, response, data = qa.exchange(port, method, qa.ADMIN + '/api/' + route, body, headers)
        calls += 1
        qa.check(status == 200, f'{method} {route}: unexpected HTTP {status}')
        qa.check(response.get_content_type() == 'application/json', f'{route}: expected JSON')
        result = json.loads(data)
        qa.check(result.get('code') == 200, f"{route}: unexpected business code {result.get('code')}")
        return result['data']

    def login(current):
        public = api('profile')['rsa']
        form = {'username': username, 'password': current, 'captcha': ''}
        account = api('user/login', {
            'username': username, 'encryptedData': encrypt(json.dumps(form), public),
        })
        session['Authorization'] = 'Bearer ' + account['token']
        profile = api('user/profile')
        qa.check(profile['username'] == username and profile.get('source') == 'LOCAL', 'Expected local account')

    def logout():
        qa.check(api('user/logout', method='POST') is True, 'Expected sign out')
        session.clear()

    login(password)
    logout()
    print('PASS: local sign-in, account menu eligibility, sign out without a request body')
    login(password)
    new_password = 'Aa7!' + secrets.token_hex(6)
    form = {'password': new_password, 're_password': new_password}
    payload = {'encryptedData': encrypt(json.dumps(form), api('profile')['rsa'])}
    qa.check(api('user/current/reset_password', payload) is True, 'Expected password change')
    # A successful change ends the session. Do not issue a second authenticated logout.
    session.clear()
    print('PASS: encrypted personal password change')
    login(new_password)
    logout()
    print(f'PASS: sign in with the new password, sign out; {calls} requests against disposable SQLite')


def main():
    from django.core.wsgi import get_wsgi_application

    qa.ADMIN, qa.CHAT = '/admin', '/chat'
    with TemporaryDirectory(prefix='kline-account-') as tmp:
        username, password = qa.configure(Path(tmp))
        app = get_wsgi_application()
        display_file = str(Path(tmp) / 'display_setting.json')
        with patch('system_manage.views.display.DISPLAY_SETTING_FILE', display_file), \
                qa.running(qa.make_server(qa.LOOPBACK, 0, app, handler_class=qa.QuietWSGI)) as backend, \
                qa.reverse_proxy(backend) as proxy:
            exercise(proxy, username, password)


if __name__ == '__main__':
    main()
