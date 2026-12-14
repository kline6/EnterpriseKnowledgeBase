"""Run with .venv/Scripts/python.exe -B scripts/test_http_admin.py.

Disposable positive-path HTTP smoke test. No deployed service, production settings,
credentials, migrations or existing databases are used. A loopback proxy forwards
to a private Django WSGI instance; this is not a browser, SSO, nginx or PostgreSQL test.
"""
import ast
import hashlib
import json
import re
import secrets
import sys
import threading
from contextlib import contextmanager
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch
from wsgiref.simple_server import WSGIRequestHandler, make_server

ROOT = Path(__file__).resolve().parents[1]
APPS = ROOT / 'apps'
LOOPBACK = '127.0.0.1'
ADMIN = '/qa/console'
CHAT = '/qa/dialog'


def isolate(name, **attrs):
    module = ModuleType(name)
    vars(module).update(attrs)
    sys.modules[name] = module


def _fixture_key(key, prefix, version):
    # Keep LocMem's Memcached compatibility warnings from printing long test session keys.
    return hashlib.sha256(f'{prefix}:{version}:{key}'.encode('utf-8')).hexdigest()


def configure(static_root):
    sys.path.insert(0, str(APPS))
    import django
    from django.conf import settings
    from common.edition import EDITION
    from kline.conf import Config

    # Read only literal configuration, never the service's environment or startup hooks.
    source = ast.parse((APPS / 'kline/settings/base/web.py').read_text(encoding='utf-8'))
    options = {node.targets[0].id: ast.literal_eval(node.value) for node in source.body
               if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
               and node.targets[0].id in ('MIDDLEWARE', 'REST_FRAMEWORK', 'SECURE_PROXY_SSL_HEADER')}
    if options['REST_FRAMEWORK'].get('UNAUTHENTICATED_USER', 'django-default') is not None:
        raise AssertionError('Web settings must use the Kline anonymous-user contract')
    auth = run_path(str(APPS / 'kline/settings/auth/web.py'))
    uri = f'file:admin_http_{secrets.token_hex(10)}?mode=memory&cache=shared'
    settings.configure(
        **options, DEBUG=False, USE_I18N=False, USE_TZ=True, TIME_ZONE='UTC',
        ROOT_URLCONF='kline.urls.web', STATIC_ROOT=str(static_root), ALLOWED_HOSTS=[LOOPBACK],
        SECRET_KEY=secrets.token_urlsafe(48), AUTH_HANDLES=auth['AUTH_HANDLES'], CHAT_AUTH_HANDLES=[],
        INSTALLED_APPS=['django.contrib.contenttypes', 'users', 'system_manage', 'models_provider'],
        DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': uri}},
        CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'KEY_FUNCTION': _fixture_key}},
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    )
    isolate('kline.settings', DEBUG=False, TIME_ZONE='UTC', edition=EDITION, STATIC_ROOT=settings.STATIC_ROOT)
    isolate('kline.const', CONFIG=Config({'ADMIN_PATH': ADMIN, 'CHAT_PATH': CHAT}), PROJECT_DIR=str(ROOT))
    # No integrations are started. User and system-management URL modules are loaded unmodified.
    for name in ('tools.urls', 'models_provider.urls', 'folders.urls', 'knowledge.urls', 'application.urls',
                 'trigger.urls', 'oss.urls', 'homepage.urls', 'chat.urls', 'oss.retrieval_urls'):
        isolate(name, app_name=name.split('.')[0], urlpatterns=[])
    isolate('qianfan.utils.utils', get_ip_address=None)
    isolate('application.models', Application=object, ApplicationAccessToken=object, ApplicationApiKey=object)
    isolate('knowledge.models', Knowledge=object)
    isolate('tools.models', Tool=object)
    isolate('models_provider.serializers.model_serializer', ModelModelSerializer=object, ModelCreateRequest=object)
    with patch('users.apps.UsersConfig.ready'):
        django.setup()

    from django.contrib.postgres.fields import ArrayField
    from django.db import connection
    from models_provider.models import Model
    from system_manage.models import (ChatUser, Log, PluginSetting, Role, RoleUserRelation, SystemSetting, UserGroup,
                                      UserGroupRelation, Workspace, WorkspaceUserRelation, WorkspaceUserResourcePermission)
    from system_manage.models.operate_log import OperateLog
    from system_manage.models.resource_mapping import ResourceMapping
    from users.models import User

    if connection.vendor != 'sqlite' or connection.settings_dict['NAME'] != uri:
        raise RuntimeError('Refusing to run against persistent storage')
    # The fixture has no resource grants. SQLite needs a type for the empty PostgreSQL array column.
    with connection.schema_editor() as schema, patch.object(ArrayField, 'db_type', return_value='text'):
        for model in (User, SystemSetting, Log, OperateLog, PluginSetting, Role, RoleUserRelation,
                      Workspace, WorkspaceUserRelation, WorkspaceUserResourcePermission, Model,
                      ResourceMapping, ChatUser, UserGroup, UserGroupRelation):
            schema.create_model(model)
    password = secrets.token_urlsafe(12)
    user = User(username='fixture_' + secrets.token_hex(4), nick_name='QA Owner', role='ADMIN')
    user.set_password(password)
    user.save()
    Model.objects.create(name='QA Model', model_type='LLM', model_name='fixture', provider='fixture', user=user)
    return user.username, password


class QuietWSGI(WSGIRequestHandler):
    def log_message(self, *args):
        pass


def exchange(port, method, path, body=None, headers=None):
    connection = HTTPConnection(LOOPBACK, port, timeout=20)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, response.headers, response.read()
    finally:
        connection.close()


@contextmanager
def running(server):
    with server:
        worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            worker.join(timeout=5)
            if worker.is_alive():
                raise RuntimeError('Loopback test worker did not stop')


@contextmanager
def reverse_proxy(backend_port):
    class Proxy(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def forward(self):
            if not self.path.startswith((ADMIN + '/', CHAT + '/')):
                self.send_error(404)
                return
            length = int(self.headers.get('Content-Length', 0))
            if not 0 <= length <= 65536:
                self.send_error(413)
                return
            body = self.rfile.read(length) if length else None
            headers = {name: self.headers[name] for name in ('Content-Type', 'Authorization', 'Cookie', 'Origin')
                       if name in self.headers}
            headers['X-Forwarded-For'] = LOOPBACK
            headers['X-Forwarded-Proto'] = 'http'
            status, incoming, data = exchange(backend_port, self.command, self.path, body, headers)
            self.send_response(status)
            for name in ('Content-Type', 'Set-Cookie', 'Location', 'Cache-Control', 'Referrer-Policy'):
                for value in incoming.get_all(name, []):
                    self.send_header(name, value)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = forward

    with running(HTTPServer((LOOPBACK, 0), Proxy)) as port:
        yield port


def check(condition, description):
    if not condition:
        raise AssertionError(description)


def _check_branding(request):
    from django.http import HttpResponse
    from django.test import RequestFactory
    from common.middleware.chat_headers_middleware import ChatHeadersMiddleware
    from kline.urls.web import page_not_found

    # Chat data is synthetic. Count calls at the cache boundary, not database queries.
    appearance = {'application_name': 'QA & Support', 'application_icon': '/qa/brand.svg?a=1&b=2'}
    lookup = 'common.middleware.chat_headers_middleware.get_application_access_token'
    with patch(lookup, return_value=None) as themed:
        for path in ('/index.html', '/favicon.ico', '/404', '/no-service', '/share/fixture'):
            request(CHAT + path)
        request(CHAT + '/missing.svg', expected=404)
        themed.assert_not_called()
    with patch(lookup, return_value=appearance) as themed:
        _, body = request(CHAT + '/fixture-room/')
        themed.assert_called_once_with('fixture-room', True)
        themed.reset_mock()
        handler = ChatHeadersMiddleware(page_not_found)
        event = RequestFactory().get(CHAT + '/fixture-room/', SCRIPT_NAME='/edge')
        response = handler(event)
        themed.assert_called_once_with('fixture-room', True)
        custom = HttpResponse('<title>Build-time title</title><link rel="icon" href="./favicon.ico"/>')
        legacy = handler.process_response(event, custom)
        for content in (body, response.content, legacy.content):
            check(b'QA &amp; Support' in content and b'/qa/brand.svg?a=1&amp;b=2' in content,
                  'Chat icon and title must survive dynamic prefixes and HTML escaping')
        check(b'/edge/qa/dialog/assets/' in response.content, 'SCRIPT_NAME must prefix asset paths')
    print('PASS: chat branding and SCRIPT_NAME; 0 theme lookups across 6 unrelated requests')


def exercise(port, username, password):
    from common.utils.rsa_util import encrypt

    calls = 0
    session = {}

    def request(path, payload=None, expected=200, method=None):
        nonlocal calls
        headers = session.copy() if path.startswith(ADMIN + '/api/') else {}
        method = method or ('GET' if payload is None else 'POST')
        body = None
        if payload is not None:
            headers['Content-Type'] = 'application/json'
            body = json.dumps(payload).encode('utf-8')
        status, received, data = exchange(port, method, path, body, headers)
        calls += 1
        check(status == expected, f'{method} {path}: expected {expected}, received HTTP {status}')
        return received, data

    def api(route, payload=None, method=None):
        headers, data = request(ADMIN + '/api/' + route, payload, method=method)
        check(headers.get_content_type() == 'application/json', f'{route}: expected JSON')
        result = json.loads(data)
        check(result.get('code') == 200, f"{route}: unexpected business code {result.get('code')}")
        return result['data'], headers

    for suffix in ('/login', '/system/user', '/system/role', '/system/workspace', '/system/resource-management/model'):
        _, html = request(ADMIN + suffix)
        check(f"prefix: '{ADMIN}'".encode() in html, 'Admin history prefix')
        check(f"chatPrefix: '{CHAT}'".encode() in html, 'Admin chat prefix')
    for mount, page in ((ADMIN, '/index.html'), (CHAT, '/share/fixture')):
        _, html = request(mount + page)
        urls = re.findall(r'(?:src|href)="([^"]+/assets/[^"]+\.(?:js|css))"', html.decode('utf-8'))
        check(any(url.endswith('.js') for url in urls), f'{mount}: missing module entry')
        for url in urls:
            check(url.startswith(mount + '/assets/'), f'{mount}: bad asset prefix')
            headers, data = request(url)
            check(data and headers.get_content_type() != 'text/html', 'Static content expected')
        _, missing = request(mount + '/api/not-a-route', expected=404)
        check(json.loads(missing)['code'] == 404, 'Unknown API must return JSON 404')
        request(mount + '/assets/absent.js', expected=404)
    print('PASS: routed SPA history, static entry files and JSON/asset 404s')

    _check_branding(request)
    initial, _ = api('display/info')
    check('title' in initial and 'theme' in initial, 'Login page appearance')
    config, _ = api('profile')
    check(config.get('edition') == 'KLINE' and config.get('product') == 'Kline', 'Kline product identity')
    check(config.get('baseline_edition') == 'CE' and config.get('license_is_valid') is False,
          'Unlicensed fixture must use the Community baseline')
    capabilities = config.get('capabilities')
    check(isinstance(capabilities, list) and all(isinstance(name, str) for name in capabilities)
          and {'role_management', 'operation_log', 'resource_management', 'workspace'}.issubset(capabilities),
          'Local capabilities missing from profile')
    print('PASS: Kline identity, CE baseline and explicit capabilities without vendor licence')

    check(bool(config['rsa']), 'Login public key is required')
    methods, _ = api('login/auth/setting')
    check(methods['login_methods'] == ['LOCAL'], 'Fresh fixture should offer local sign-in')
    form = json.dumps({'username': username, 'password': password})
    account, headers = api('user/login', {'username': username, 'encryptedData': encrypt(form, config['rsa'])})
    cookies = SimpleCookie()
    cookies.load(headers['Set-Cookie'])
    cookie = cookies['mk_file_auth']
    check(cookie['httponly'] and cookie['path'] == ADMIN, 'Login cookie scope')
    session['Authorization'] = 'Bearer ' + account['token']
    session['Cookie'] = cookie.OutputString(attrs=[])
    profile, _ = api('user/profile')
    check(profile['username'] == username and 'ADMIN' in profile['role'], 'Current user mismatch')
    print('PASS: encrypted form login, scoped cookie, authenticated profile via real UserToken')

    saved, _ = api('display/update', {'title': 'QA Console'}, method='PUT')
    appearance, _ = api('display/info')
    check(saved is True and appearance == {**initial, 'title': 'QA Console'}, 'Appearance update did not persist')
    print('PASS: public appearance, authenticated admin update, isolated file readback')

    directory, _ = api('user_manage/1/20')
    check(directory['total'] == 1, 'Admin user listing')
    roles, _ = api('system/role')
    check('custom_role' in roles, 'Role view contract')
    groups, _ = api('system/group')
    check(groups == [], 'New fixture should have no groups')
    group, _ = api('system/group', {'name': 'QA group'})
    groups, _ = api('system/group')
    check(groups[0]['id'] == group['id'], 'Created group must appear')
    space, _ = api('system/workspace', {'name': 'QA space'})
    spaces, _ = api('system/workspace')
    check(space['id'] in [item['id'] for item in spaces], 'Created workspace must appear')
    models, _ = api('system/resource/model/1/20?name=QA')
    check(models['total'] == 1 and models['records'][0]['nick_name'] == 'QA Owner', 'Model owner mismatch')
    logs, _ = api('operate_log/1/20?menu=workspace')
    check(any(row['workspace_id'] == space['id'] and row['user']['username'] == username
              for row in logs['records']), 'Workspace audit event not found')
    print('PASS: user/role lists, group/workspace write and readback, model search and operation log')
    logged_out, _ = api('user/logout', {})
    session.clear()
    check(logged_out is True, 'Logout failed')
    print(f'PASS: successful logout; {calls} local HTTP requests through the disposable proxy')


def main():
    from django.core.wsgi import get_wsgi_application

    for app in ('admin', 'chat'):
        if not (APPS / 'static' / app / 'index.html').is_file():
            raise RuntimeError('HTTP verification requires both prebuilt SPA entries under apps/static')
    username, password = configure(APPS / 'static')
    app = get_wsgi_application()
    with TemporaryDirectory(prefix='kline-http-') as tmp:
        display_file = str(Path(tmp) / 'display_setting.json')
        with patch('system_manage.views.display.DISPLAY_SETTING_FILE', display_file), \
                running(make_server(LOOPBACK, 0, app, handler_class=QuietWSGI)) as backend, \
                reverse_proxy(backend) as proxy:
            exercise(proxy, username, password)


if __name__ == '__main__':
    main()
