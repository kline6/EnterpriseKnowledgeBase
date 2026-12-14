"""Offline 30-person OIDC acceptance run: .venv/Scripts/python.exe -B scripts/test_http_sso.py.

Only loopback: disposable IdP, reverse proxy and the project's Django WSGI routes.
The IdP simulates the employee choosing an account; the code exchange, S256 proof,
RS256/JWKS, app session, profile and logout use HTTP. No browser JS, external IdP,
real users, migrated database or deployed configuration. Run in a fresh process.
"""
import hashlib
import json
import os
import secrets
import time
from base64 import urlsafe_b64encode
from collections import Counter
from dataclasses import dataclass
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
from urllib.parse import parse_qsl, urlencode, urlsplit
from wsgiref.simple_server import make_server

import requests
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from test_http_admin import ADMIN, APPS, LOOPBACK, QuietWSGI, check, configure, reverse_proxy, running

DEPARTMENTS = ('Design', 'Operations', 'Support')
CALLBACK = ADMIN + '/login/oidc/callback'
OIDC_PATH = ADMIN + '/api/login/oidc/'


@dataclass(frozen=True)
class Employee:
    number: int
    department: str
    subject: str
    user_id: str | None
    active: bool
    role: str

    @property
    def username(self):
        return f'fiction_{self.number:02d}'

    @property
    def email(self):
        return f'{self.username}@atlas-studio.invalid'


def employees(owner):
    from django.contrib.auth.hashers import make_password
    from users.models import User

    # Reuse the isolated fixture owner. Only members assigned to the app have local records.
    check(User.objects.count() == 1, 'Expected a fresh isolated fixture')
    directory = []
    for number in range(1, 31):
        department = DEPARTMENTS[(number - 1) // 10]
        user = User.objects.get(username=owner) if number == 1 else User()
        active, assigned = number != 29, number != 30
        person = Employee(number, department, f'atlas-{number:02d}', str(user.id) if assigned else None,
                          active, 'ADMIN' if number == 1 else 'USER')
        if assigned:
            user.username, user.nick_name = person.username, f'{department} {number:02d}'
            user.email, user.role, user.source = person.email, person.role, 'OIDC'
            user.is_active, user.password = active, make_password(None)
            user.save()
        directory.append(person)
    check(Counter(p.department for p in directory) == dict.fromkeys(DEPARTMENTS, 10), 'Roster size')
    return directory


def b64(data):
    return urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


class Company(HTTPServer):
    """In-memory provider for one isolated test run. No endpoints select user or client configuration."""
    def __init__(self, app):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid, self.client_id = secrets.token_hex(12), secrets.token_hex(12)
        self.redirect_uri = app + CALLBACK
        self.stats, self.codes = Counter(), {}
        self.person, self.sso = None, None
        super().__init__((LOOPBACK, 0), Provider)
        self.issuer = f'http://{LOOPBACK}:{self.server_port}'

    def public_key(self):
        numbers = self.key.public_key().public_numbers()
        return {'kty': 'RSA', 'alg': 'RS256', 'use': 'sig', 'kid': self.kid,
                'e': b64(numbers.e.to_bytes((numbers.e.bit_length() + 7) // 8, 'big')),
                'n': b64(numbers.n.to_bytes(self.key.key_size // 8, 'big'))}

    def issue(self, person, nonce):
        now = int(time.time())
        header = {'alg': 'RS256', 'kid': self.kid, 'typ': 'JWT'}
        claims = {'sub': person.subject, 'iss': self.issuer, 'aud': self.client_id, 'nonce': nonce,
                  'iat': now, 'exp': now + 180, 'email': person.email, 'department': person.department}
        message = '.'.join(b64(json.dumps(value).encode()) for value in (header, claims))
        signature = self.key.sign(message.encode('ascii'), padding.PKCS1v15(), hashes.SHA256())
        return message + '.' + b64(signature)


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Do not emit transient authorization data.

    def reply(self, status, data=None, **headers):
        body = json.dumps(data).encode() if data is not None else b''
        self.send_response(status)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        company = self.server
        path = urlsplit(self.path)
        if path.path == '/keys':
            company.stats['jwks'] += 1
            return self.reply(200, {'keys': [company.public_key()]})
        form = dict(parse_qsl(path.query))
        if (path.path != '/authorize' or company.person is None or form.get('response_type') != 'code'
                or form.get('client_id') != company.client_id or form.get('redirect_uri') != company.redirect_uri
                or 'openid' not in form.get('scope', '').split() or form.get('code_challenge_method') != 'S256'
                or not all(form.get(key) for key in ('state', 'nonce', 'code_challenge'))):
            return self.reply(400)
        headers = {}
        if company.sso is None:
            # First visit simulates this fictitious employee completing corporate sign-in.
            company.stats['first'] += 1
            company.sso = secrets.token_urlsafe(24)
            headers['Set-Cookie'] = f'qa_company={company.sso}; HttpOnly; Path=/authorize; SameSite=Lax'
        else:
            jar = SimpleCookie(self.headers.get('Cookie', ''))
            if 'qa_company' not in jar or jar['qa_company'].value != company.sso:
                return self.reply(400)
            company.stats['sso'] += 1
        code = secrets.token_urlsafe(24)
        company.codes[code] = (company.person, form['nonce'], form['code_challenge'])
        location = company.redirect_uri + '?' + urlencode({'code': code, 'state': form['state']})
        return self.reply(302, Location=location, **headers)

    def do_POST(self):
        company = self.server
        length = int(self.headers.get('Content-Length', '0'))
        if self.path != '/token' or not 0 < length <= 8192:
            return self.reply(400)
        form = dict(parse_qsl(self.rfile.read(length).decode()))
        pending = company.codes.pop(form.get('code'), None)
        if (pending is None or form.get('grant_type') != 'authorization_code'
                or form.get('client_id') != company.client_id or form.get('redirect_uri') != company.redirect_uri):
            return self.reply(400)
        person, nonce, challenge = pending
        computed = b64(hashlib.sha256(form.get('code_verifier', '').encode('ascii')).digest())
        if not secrets.compare_digest(challenge, computed):
            return self.reply(400)
        company.stats['token'] += 1
        self.reply(200, {'id_token': company.issue(person, nonce), 'access_token': secrets.token_urlsafe(24),
                         'token_type': 'Bearer', 'expires_in': 180})


def request(session, url, expected=200, data=None, headers=None):
    # Follow only explicit, checked loopback destinations. Never consult HTTP_PROXY or netrc.
    parts = urlsplit(url)
    check(parts.scheme == 'http' and parts.hostname == LOOPBACK, 'Not a fixture destination')
    method = 'GET' if data is None else 'POST'
    response = session.request(method, url, json=data, headers=headers, timeout=15, allow_redirects=False)
    check(response.status_code == expected, f'{method} {parts.path}: HTTP {response.status_code}, expected {expected}')
    return response


def success(response):
    result = response.json()
    check(result.get('code') == 200, f'{urlsplit(response.url).path}: unexpected code {result.get("code")}')
    return result['data']


def round_trip(company, app, person, session):
    allowed = person.active and person.user_id is not None
    start = request(session, app + OIDC_PATH + 'start', 302)
    cookie = SimpleCookie(start.headers['Set-Cookie'])['kline_oidc_browser']
    check(cookie['httponly'] and cookie['samesite'].lower() == 'lax' and cookie['path'] == OIDC_PATH
          and 0 < int(cookie['max-age']) <= 300, 'Browser cookie scope or lifetime')
    target = start.headers['Location']
    check(target.partition('?')[0] == company.issuer + '/authorize', 'Unexpected provider location')
    redirect = request(session, target, 302).headers['Location']
    check(redirect.partition('?')[0] == company.redirect_uri, 'Unexpected callback location')
    shell = request(session, redirect)
    check('text/html' in shell.headers['Content-Type'] and shell.content, 'Missing SPA callback shell')

    # Reproduce the Vue callback's form exchange without executing JavaScript.
    params = dict(parse_qsl(urlsplit(redirect).query))
    callback = request(session, app + OIDC_PATH + 'callback', 200 if allowed else 403,
                       data={'code': params['code'], 'state': params['state']}, headers={'Origin': app})
    for response in (start, shell, callback):
        check('no-store' in response.headers.get('Cache-Control', '')
              and response.headers.get('Referrer-Policy') == 'no-referrer',
              f'{urlsplit(response.url).path}: expected no-store and no-referrer')
    check('kline_oidc_browser' not in session.cookies, 'One-shot browser cookie not cleared')
    if not allowed:
        denial = callback.json()
        check(denial.get('code') == 403 and not (denial.get('data') or {}).get('token')
              and 'mk_file_auth' not in session.cookies, 'Unassigned or inactive employee received an app session')
        return
    account = success(callback)
    check(account.get('token') and 'mk_file_auth' in session.cookies, 'Expected Kline session')
    auth = {'Authorization': 'Bearer ' + account['token']}
    api = app + ADMIN + '/api/'
    me = success(request(session, api + 'user/profile', headers=auth))
    check((me['id'], me['username'], me['email'], me['source']) ==
          (person.user_id, person.username, person.email, 'OIDC'), 'Profile does not match the employee')
    expected = {'ADMIN', 'WORKSPACE_MANAGE:/WORKSPACE/default'} if person.role == 'ADMIN' else {
        'USER', 'USER:/WORKSPACE/default'}
    check(set(me['role']) == expected and me['role_name'] == [person.role] and not me['is_edit_password'],
          'Profile did not preserve the local role and sign-in source')
    company.stats['profiles'] += 1
    if person.role == 'ADMIN':
        listing = success(request(session, api + 'user_manage/1/50', headers=auth))
        check(listing['total'] == 29, 'Preassigned directory size changed')
    check(success(request(session, api + 'user/logout', data={}, headers=auth)) is True, 'Application logout')
    company.stats['logouts'] += 1


def check_audit(directory):
    from system_manage.models.operate_log import OperateLog

    expected = Counter({('200', p.username, p.user_id): 2 for p in directory if p.active and p.user_id})
    expected[('403', '', '')] = 2
    actual = Counter()
    for event in OperateLog.objects.filter(menu='login'):
        check(event.operate == '\u767b\u5f55' and event.operation_object == {}
              and event.details == {'path': OIDC_PATH + 'callback', 'method': 'POST'}, 'Unexpected OIDC audit fields')
        actual[(event.status, event.user_name, event.user_id)] += 1
    check(actual == expected, 'Login audit must identify each success and keep both denials anonymous')
    print('PASS: 58 login events with minimal fields, 56 assigned and 2 anonymous denials')


def exercise(app, company, directory):
    from users.models import User

    with requests.Session() as session:
        session.trust_env = False
        methods = success(request(session, app + ADMIN + '/api/login/auth/setting'))
        check('OIDC' in methods['login_methods'], 'OIDC is not advertised by the login settings endpoint')
    for person in directory:
        company.person, company.sso = person, None
        with requests.Session() as session:
            session.trust_env = False
            round_trip(company, app, person, session)
            if person.active and person.user_id is not None:
                # App-only logout leaves the synthetic IdP signed in for the next SSO.
                round_trip(company, app, person, session)
        company.person, company.sso = None, None
    check(User.objects.count() == 29 and User.objects.filter(is_active=True).count() == 28,
          'Sign-in must not create or enable a local account')
    for operation, count in {'first': 30, 'sso': 28, 'token': 58, 'profiles': 56, 'logouts': 56}.items():
        check(company.stats[operation] == count, f'Unexpected {operation} count')
    check(company.stats['jwks'] > 0 and not company.codes, 'Expected JWKS and completed exchanges')
    check_audit(directory)
    print('PASS: Atlas Studio (fictional), Design / Operations / Support, 10 employees each')
    print('PASS: 28 assigned active (1 admin, 27 users), 1 disabled and 1 unassigned denied with HTTP 403')
    print('PASS: 58 authorization-code + S256 exchanges, RS256 ID tokens, JWKS via loopback HTTP')
    print('PASS: no-store and no-referrer on start, callback SPA and JSON responses')
    print('PASS: 56 identity/role profiles and app logouts, including 28 repeat SSO via the IdP cookie')


def main():
    from django.conf import settings
    from django.core.wsgi import get_wsgi_application

    static_root = APPS / 'static'
    check((static_root / 'admin/index.html').is_file(), 'Build the admin SPA before running the smoke test')
    owner, _ = configure(static_root)
    from kline.const import CONFIG

    directory = employees(owner)
    settings.KLINE_OIDC_TEST_LOOPBACK = True
    wsgi = get_wsgi_application()
    with patch.dict(os.environ, {'NO_PROXY': LOOPBACK, 'no_proxy': LOOPBACK}), \
            running(make_server(LOOPBACK, 0, wsgi, handler_class=QuietWSGI)) as backend, \
            reverse_proxy(backend) as proxy:
        app = f'http://{LOOPBACK}:{proxy}'
        company = Company(app)
        with running(company):
            oidc = {'enabled': True, 'issuer': company.issuer, 'client_id': company.client_id,
                    'authorization_endpoint': company.issuer + '/authorize', 'token_endpoint': company.issuer + '/token',
                    'jwks_uri': company.issuer + '/keys', 'redirect_uri': company.redirect_uri,
                    'bindings': {p.subject: p.user_id for p in directory if p.user_id is not None}}
            with patch.dict(CONFIG, {'OIDC': oidc}):
                exercise(app, company, directory)


if __name__ == '__main__':
    main()
