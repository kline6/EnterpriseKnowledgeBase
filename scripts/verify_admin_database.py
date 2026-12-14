"""Run .venv/Scripts/python.exe -B scripts/verify_admin_database.py from the project.

Uses a new process with SQLite in memory, no migrations, no network services, and
synthetic users. The two migration callbacks run against mock connections only.
This is not a substitute for a PostgreSQL upgrade rehearsal or a load test.
"""
import ast
import json
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import django
from django.conf import settings

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / 'apps'


def configure():
    sys.path.insert(0, str(APP_DIR))
    settings.configure(
        SECRET_KEY='isolated-tests-only',
        INSTALLED_APPS=['django.contrib.contenttypes', 'users.apps.UsersConfig', 'system_manage'],
        DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
        USE_TZ=True, TIME_ZONE='Asia/Shanghai', USE_I18N=False,
        CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
        AUTH_HANDLES=[], CHAT_AUTH_HANDLES=[],
        REST_FRAMEWORK={'UNAUTHENTICATED_USER': None, 'DEFAULT_AUTHENTICATION_CLASSES': []},
    )
    # The normal packages import service configuration, Celery and unrelated model providers.
    for name in ('kline.settings', 'system_manage.views', 'system_manage.serializers'):
        package = ModuleType(name)
        package.__path__ = [str(APP_DIR.joinpath(*name.split('.')))]
        sys.modules[name] = package
    sys.modules['kline.settings'].edition = 'CE'
    sys.modules['kline.settings'].TIME_ZONE = settings.TIME_ZONE
    with patch('users.apps.UsersConfig.ready'):
        django.setup()
    from django.db import connection
    from system_manage.models.chat_user import ResourceChatUserGroupAuthorize, UserGroup
    from system_manage.models.operate_log import OperateLog
    from system_manage.models.workspace import Workspace, WorkspaceUserRelation
    from system_manage.models.xpack import PluginSetting, Role
    from users.models import User

    if connection.vendor != 'sqlite' or connection.settings_dict['NAME'] != ':memory:':
        raise RuntimeError('Refusing to use a persistent database')
    with connection.schema_editor() as schema:
        for model in (User, Workspace, WorkspaceUserRelation, Role, OperateLog, PluginSetting,
                      UserGroup, ResourceChatUserGroupAuthorize):
            schema.create_model(model)


def admin_routes():
    """Use the actual route declarations, without importing providers or the full project URLconf."""
    from django.urls import path
    from system_manage.views import operate_log, workspace

    routes = []
    source = ast.parse((APP_DIR / 'system_manage' / 'urls.py').read_text(encoding='utf-8'))
    for call in ast.walk(source):
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != 'path':
            continue
        if len(call.args) < 2 or not isinstance(call.args[1], ast.Call):
            continue
        view = getattr(call.args[1].func, 'value', None)
        if not isinstance(view, ast.Attribute) or not isinstance(view.value, ast.Name) or view.value.id != 'views':
            continue
        target = getattr(workspace, view.attr, None) or getattr(operate_log, view.attr, None)
        if target is not None:
            routes.append(path('admin/api/' + ast.literal_eval(call.args[0]), target.as_view()))
    return tuple(routes)


def route_and_query_tests():
    from django.db import connection
    from django.test import TestCase
    from django.test.utils import CaptureQueriesContext
    from django.urls import resolve
    from rest_framework.test import APIRequestFactory, force_authenticate

    from common.middleware.resource_alias_middleware import ResourceAliasMiddleware
    from system_manage.models.workspace import Workspace, WorkspaceUserRelation
    from users.models import User

    routes = admin_routes()

    def dispatch(request):
        match = resolve(request.path_info, urlconf=routes)
        request.resolver_match = match
        return match.func(request, **match.kwargs)

    class AdminRouteQueries(TestCase):
        def setUp(self):
            self.actor = User.objects.create(username='operator', nick_name='Reviewer', role='ADMIN')
            self.client_api = ResourceAliasMiddleware(dispatch)
            self.factory = APIRequestFactory()

        def call(self, verb, url, data=None):
            request = getattr(self.factory, verb)('/admin/api/' + url, data, format='json')
            force_authenticate(request, user=self.actor, token=SimpleNamespace(role_list=['ADMIN'], permission_list=[]))
            response = self.client_api(request)
            payload = json.loads(response.content)
            self.assertEqual(payload['code'], 200, payload.get('message'))
            return payload['data']

        def test_admin_route_contracts(self):
            base = 'system/workspace'
            created = self.call('post', base, {'name': 'Engineering'})
            url = base + '/' + created['id']
            self.call('post', url + '/add_member', [{'user_ids': [str(self.actor.pk)], 'role_ids': ['USER']}])
            member = self.call('get', url + '/user_list/1/20')['records'][0]
            self.call('post', url + '/remove_member/' + member['user_relation_id'])
            self.assertEqual(self.call('get', url + '/user_list/1/20')['total'], 0)
            self.assertEqual(self.call('get', 'operate_log/1/20')['total'], 0)
            self.assertTrue(self.call('get', 'operate_log/menu_operation_option/'))
            self.call('post', 'operate_log/save', {'clean_time': 15})
            self.assertEqual(self.call('get', 'operate_log/get_clean_time'), 15)

        def test_query_budget_against_legacy_query_shapes(self):
            # Replay the prior per-workspace COUNT and per-member SELECT query shapes
            # on the exact same synthetic data. Do not infer wall time from these counts.
            spaces = Workspace.objects.bulk_create([Workspace(name=f'Area {i}') for i in range(7)])
            users = User.objects.bulk_create([User(username=f'u{i}', nick_name=f'n{i}', role='USER') for i in range(16)])
            WorkspaceUserRelation.objects.bulk_create([
                WorkspaceUserRelation(workspace=spaces[0], user=user) for user in users
            ])
            wid = str(spaces[0].pk)
            with CaptureQueriesContext(connection) as prior_list:
                User.objects.count()
                for space in Workspace.objects.order_by('create_time'):
                    WorkspaceUserRelation.objects.filter(workspace=space).count()
            with CaptureQueriesContext(connection) as prior_page:
                space = Workspace.objects.filter(pk=wid).first()
                rows = list(WorkspaceUserRelation.objects.filter(workspace=space).order_by('-create_time'))
                for row in rows:
                    User.objects.filter(id=row.user_id).first()
            with CaptureQueriesContext(connection) as current_list:
                result = self.call('get', 'system/workspace')
            with CaptureQueriesContext(connection) as current_page:
                page = self.call('get', f'system/workspace/{wid}/user_list/2/4')
            self.assertEqual(next(item['user_count'] for item in result if item['id'] == wid), 16)
            self.assertEqual((page['total'], len(page['records'])), (16, 4))
            self.assertEqual((len(prior_list), len(current_list)), (9, 2))
            self.assertEqual((len(prior_page), len(current_page)), (18, 3))
            print(f'Legacy SQL replay -> actual routed view: workspace list {len(prior_list)} -> {len(current_list)}; '
                  f'member page {len(prior_page)} -> {len(current_page)}.')

    return unittest.defaultTestLoader.loadTestsFromTestCase(AdminRouteQueries)


def main():
    configure()
    suite = unittest.defaultTestLoader.loadTestsFromNames([
        'system_manage.test_operate_log',
        'system_manage.test_workspace_queries',
        'system_manage.test_collation_migrations',
    ])
    suite.addTests(route_and_query_tests())
    return not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()


if __name__ == '__main__':
    sys.exit(main())
