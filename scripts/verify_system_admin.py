"""Run with .venv/Scripts/python.exe -B scripts/verify_system_admin.py.

Exercise the local admin URL declarations, DRF views, serializers and ORM with an
in-memory SQLite database. No production settings, migrations, external services
or authentication providers are started. The request actor is synthetic.
"""
import ast
import json
import os
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import django
from django.conf import settings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'apps'))
from common.edition import EDITION

settings.configure(
    INSTALLED_APPS=['users', 'system_manage'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    SECRET_KEY='test-only', AUTH_HANDLES=[], CHAT_AUTH_HANDLES=[],
    USE_TZ=True, TIME_ZONE='UTC', USE_I18N=False,
    REST_FRAMEWORK={
        'UNAUTHENTICATED_USER': None,
        'EXCEPTION_HANDLER': 'common.exception.handle_exception.handle_exception',
    },
)
for module, attrs in {
    'kline.settings': {'TIME_ZONE': 'UTC', 'edition': EDITION, 'DEBUG': False},
    'kline.conf': {'PROJECT_DIR': str(ROOT)}, 'kline.const': {'CONFIG': {}},
}.items():
    stub = ModuleType(module)
    vars(stub).update(attrs)
    sys.modules[module] = stub
# UsersConfig.ready imports the deployment's Celery workers.
with patch('users.apps.UsersConfig.ready'):
    django.setup()

from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import path, resolve
from rest_framework.test import APIRequestFactory, force_authenticate

from common.database_model_manage.database_model_manage import DatabaseModelManage
from common.exception.app_exception import AppApiException
from common.utils.common import password_verify, valid_license
from common.utils.rsa_util import encrypt
from system_manage.models import (ChatUser, UserGroup, UserGroupRelation, ResourceChatUserAuthorize,
                                  ResourceChatUserGroupAuthorize, Role, RoleUserRelation, SystemSetting,
                                  PluginSetting, Workspace, WorkspaceUserRelation)
from users.models import User
from users.serializers.user import UserManageSerializer

if connection.vendor != 'sqlite' or connection.settings_dict['NAME'] != ':memory:':
    raise RuntimeError('The test must never use the application database')
with connection.schema_editor() as editor:
    for model in (User, Role, RoleUserRelation, ChatUser, UserGroup, UserGroupRelation,
                  ResourceChatUserAuthorize, ResourceChatUserGroupAuthorize, SystemSetting, PluginSetting,
                  Workspace, WorkspaceUserRelation):
        editor.create_model(model)


def load_admin_routes():
    # Load only the target views; importing the entire URLconf also starts model providers.
    root = ROOT / 'apps' / 'system_manage'
    views = SimpleNamespace()
    for name in ('xpack', 'system_profile', 'valid', 'display'):
        spec = spec_from_file_location(name + '_views', root / 'views' / (name + '.py'))
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        for cls_name, cls in vars(module).items():
            if isinstance(cls, type) and cls.__module__ == module.__name__:
                setattr(views, cls_name, cls)
    routes = []
    source = ast.parse((root / 'urls.py').read_text(encoding='utf-8'))
    for statement in source.body:
        if not isinstance(statement, ast.Assign) or not isinstance(statement.value, ast.List):
            continue
        for call in statement.value.elts:
            if not isinstance(call, ast.Call) or not isinstance(call.args[1], ast.Call):
                continue
            name = call.args[1].func.value
            if not isinstance(name, ast.Attribute) or not hasattr(views, name.attr):
                continue
            if not isinstance(name.value, ast.Name) or name.value.id != 'views':
                continue
            options = {kw.arg: ast.literal_eval(kw.value) for kw in call.args[1].keywords}
            routes.append(path(ast.literal_eval(call.args[0]), getattr(views, name.attr).as_view(**options)))
    return tuple(routes)


ROUTES = load_admin_routes()
FACTORY = APIRequestFactory()


class SystemAdminContracts(unittest.TestCase):
    def setUp(self):
        self.tx = transaction.atomic()
        self.tx.__enter__()
        self.actor = User.objects.create(username='admin', nick_name='Administrator', role='ADMIN')
        self.user = User.objects.create(username='operator', nick_name='Jane', role='USER')
        self.uid = str(self.user.id)

    def tearDown(self):
        transaction.set_rollback(True)
        self.tx.__exit__(None, None, None)

    def call(self, method, url, data=None, *, error=False):
        match = resolve('/' + url, urlconf=ROUTES)
        request = getattr(FACTORY, method)('/' + url, data, format='json')
        auth = SimpleNamespace(role_list=['ADMIN'], permission_list=[])
        force_authenticate(request, user=self.actor, token=auth)
        response = match.func(request, **match.kwargs)
        result = json.loads(response.content)
        if error:
            self.assertNotEqual(result['code'], 200, result)
            self.assertNotEqual(result['code'], 500, result)
        else:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(result['code'], 200, result.get('message'))
        return result['data']

    def new_group(self, name='Support'):
        return self.call('post', 'system/group', {'name': name})['id']

    def new_chat_user(self, groups):
        return self.call('post', 'system/chat_user', {
            'username': 'example', 'nick_name': 'Chat User',
            'password': encrypt('Sample1!'), 'encrypted': True, 'user_group_ids': groups,
        })

    def test_chat_user_create_edit_and_password_reset(self):
        group = self.new_group()
        user = self.new_chat_user([group])
        self.assertEqual(user['user_group_ids'], [group])
        self.assertEqual(user['user_group_names'], ['Support'])
        self.assertTrue(password_verify('Sample1!', ChatUser.objects.get().password))
        url = 'system/chat_user/' + user['id']
        edited = self.call('put', url, {'user_group_ids': [], 'nick_name': 'Changed'})
        self.assertEqual(edited['user_group_ids'], [])
        password = 'Changed1!'
        payload = {'encryptedData': encrypt(json.dumps({'password': password, 're_password': password}))}
        self.call('put', url + '/re_password', payload)
        self.assertTrue(password_verify(password, ChatUser.objects.get().password))
        self.call('post', 'system/chat_user/batch_delete', [user['id']])
        self.assertEqual(ChatUser.objects.count(), 0)

    def test_group_rename_keeps_membership_and_id(self):
        group = self.new_group()
        user = self.new_chat_user([group])
        self.assertEqual(self.call('post', 'system/group', {'id': group, 'name': 'Renamed'})['id'], group)
        self.assertEqual(self.call('get', 'system/group'), [{'id': group, 'name': 'Renamed', 'user_count': 1}])
        members = self.call('get', f'system/group/{group}/user_list/1/20', {'username': 'exam'})
        self.assertEqual(members['records'][0]['user_id'], user['id'])
        relation = members['records'][0]['user_group_relation_id']
        self.call('post', f'system/group/{group}/remove_member', {'group_relation_ids': [relation]})
        self.assertFalse(UserGroupRelation.objects.exists())
        self.call('post', f'system/group/{group}/add_member', {'user_ids': [user['id']]})
        self.assertEqual(UserGroupRelation.objects.count(), 1)

    def test_group_append_replace_and_rollback(self):
        first, second = self.new_group(), self.new_group('Sales')
        user = self.new_chat_user([first])
        data = {'ids': [user['id']], 'user_group_ids': [second, second], 'is_append': True}
        for _ in range(2):
            self.call('post', 'system/chat_user/batch_add_group', data)
        self.assertEqual(UserGroupRelation.objects.count(), 2)
        self.call('post', 'system/chat_user/batch_add_group', {**data, 'is_append': False})
        self.assertEqual(UserGroupRelation.objects.get().group_id, second)
        self.call('put', 'system/chat_user/' + user['id'],
                  {'nick_name': 'Not saved', 'user_group_ids': ['absent']}, error=True)
        self.assertEqual(ChatUser.objects.get().nick_name, 'Chat User')
        self.assertEqual(UserGroupRelation.objects.get().group_id, second)

    def test_filter_and_query_count(self):
        group = self.new_group()
        users = [ChatUser.objects.create(username=f'user-{i}', nick_name=f'Display-{i}',
                                         is_active=i % 2 == 0, source='LOCAL') for i in range(10)]
        self.call('post', f'system/group/{group}/add_member', {'user_ids': [str(user.id) for user in users]})
        with CaptureQueriesContext(connection) as queries:
            page = self.call('get', 'system/chat_user/user_manage/1/20', {'is_active': 'false', 'source': 'LOCAL'})
        self.assertEqual(page['total'], 5)
        self.assertLessEqual(len(queries), 3)
        self.assertEqual(self.call('get', f'system/group/{group}/user_list/1/20', {'source': 'CAS'})['total'], 0)
        self.assertEqual(self.call('get', 'system/chat_user/user_manage/1/20', {'nick_name': 'user-'})['total'], 0)
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.call('get', 'system/group')[0]['user_count'], 10)
        self.assertEqual(len(queries), 1)

    def test_builtin_and_custom_role_membership(self):
        self.assertEqual(self.call('get', 'system/role/ADMIN/user_list/1/20')['total'], 1)
        role = self.call('post', 'system/role', {'role_name': 'Support', 'role_type': 'USER'})
        base = 'system/role/' + role['id']
        data = {'members': [{'user_ids': [self.uid], 'workspace_ids': ['default']}]}
        self.call('post', base + '/add_member', data)
        self.assertEqual(self.call('get', 'system/role')['custom_role'][0]['user_count'], 1)
        self.assertEqual(self.call('get', base + '/user_list/1/20', {'username': 'other'})['total'], 0)
        row = self.call('get', base + '/user_list/1/20', {'nick_name': 'jane'})['records'][0]
        self.assertEqual(row['user_id'], self.uid)
        self.call('delete', base + '/remove_member/' + row['user_relation_id'])
        self.assertFalse(RoleUserRelation.objects.exists())

    def test_batch_role_routes_and_readback(self):
        first, second = [str(Role.objects.create(name=name).id) for name in ('A', 'B')]
        self.call('post', 'user_manage/batch/add_role',
                  {'ids': [self.uid], 'role_ids': [first], 'is_append': True})
        setting = [{'role_id': second, 'workspace_ids': ['default']}]
        self.call('post', 'user_manage/batch/add_role_ee',
                  {'ids': [self.uid], 'role_setting': setting, 'is_append': False})
        self.assertEqual(str(RoleUserRelation.objects.get().role_id), second)
        page = UserManageSerializer.Query(data={'username': 'operator'}).page(1, 10, str(self.actor.id))
        self.assertEqual(page['records'][0]['role_setting'][1], setting[0])
        self.call('post', 'user_manage/batch/add_role_ee', {
            'ids': [self.uid], 'role_setting': [{'role_id': first, 'workspace_ids': ['unsupported']}],
        }, error=True)
        self.assertEqual(str(RoleUserRelation.objects.get().role_id), second)
        UserManageSerializer.Operate(data={'id': self.uid}).edit({'is_active': False}, str(self.actor.id))
        self.assertEqual(str(RoleUserRelation.objects.get().role_id), second)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertEqual(self.user.role, 'USER')

    def test_reviewed_directory_policy_applies_and_reverses_on_next_request(self):
        from common.auth.handle.impl.user_token import get_auth

        role = self.call('post', 'system/role', {'role_name': 'Directory', 'role_type': 'USER'})
        base = 'system/role/' + role['id']
        tree = self.call('get', base + '/permission')
        choices = [p for module in tree for item in module['children'] for p in item['permission']]
        self.assertEqual({item['id'] for item in choices}, {'ROLE:READ', 'USER_MANAGEMENT:READ'})
        self.assertTrue(all(item['enable'] is False for item in choices))
        self.assertEqual(self.call('get', 'system/role')['custom_role'][0]['local_policy'], 'directory_v1')
        # Keep the existing resource-permission cache populated throughout grant and withdrawal.
        with patch('common.auth.handle.impl.user_token.get_permission_list', return_value=['existing_resource']):
            def permissions():
                auth = get_auth(self.user)
                self.assertEqual(set(auth.role_list), {'USER', 'USER:/WORKSPACE/default'})
                return set(auth.permission_list)

            self.call('post', base + '/permission', [{'id': 'ROLE:READ', 'enable': True}])
            self.assertEqual(permissions(), {'existing_resource'})
            self.call('post', base + '/add_member', {'members': [{'user_ids': [self.uid]}]})
            self.assertEqual(permissions(), {'existing_resource', 'ROLE:READ'})
            self.call('post', base + '/permission', [{'id': 'USER_MANAGEMENT:READ', 'enable': True}])
            self.assertEqual(permissions(), {'existing_resource', 'USER_MANAGEMENT:READ'})
            self.call('post', base + '/permission', [])
            self.assertEqual(permissions(), {'existing_resource'})
            self.call('post', base + '/permission', [{'id': 'ROLE:READ', 'enable': True}])
            relation = RoleUserRelation.objects.get(user=self.user)
            self.call('delete', base + '/remove_member/' + str(relation.pk))
            self.assertEqual(permissions(), {'existing_resource'})

    def test_legacy_role_settings_and_workspace_memberships_never_enable_grants(self):
        from system_manage.local_permissions import directory_grants

        legacy = Role.objects.create(name='Legacy', type='USER', permissions=[{'id': 'ROLE:READ', 'enable': True}])
        RoleUserRelation.objects.create(role=legacy, user=self.user)
        self.assertEqual(directory_grants(self.user), [])
        self.assertEqual(self.call('get', 'system/role')['custom_role'][0]['local_policy'], 'legacy')
        self.call('post', f'system/role/{legacy.pk}/permission', [], error=True)
        legacy.refresh_from_db()
        self.assertIsNone(legacy.local_grants)
        self.assertEqual(legacy.permissions, [{'id': 'ROLE:READ', 'enable': True}])
        role = self.call('post', 'system/role', {'role_name': 'Directory', 'role_type': 'USER'})
        self.call('post', 'system/role/' + role['id'] + '/permission', [{'id': 'ROLE:READ', 'enable': True}])
        space = Workspace.objects.create(name='Space')
        WorkspaceUserRelation.objects.create(user=self.user, workspace=space, role=role['id'])
        self.assertEqual(directory_grants(self.user), [])

    def test_directory_only_accepts_explicit_supported_grants(self):
        from system_manage.local_permissions import directory_grants

        role = self.call('post', 'system/role', {'role_name': 'Reviewed', 'role_type': 'USER'})
        base = 'system/role/' + role['id']
        self.call('post', base + '/permission', [{'id': 'ROLE:READ', 'enable': True}])
        self.call('post', 'user_manage/batch/add_role', {'ids': [self.uid], 'role_ids': [role['id']]})
        # Supported role editors send JSON booleans. Unsupported options must not partially replace a policy.
        for entries in ([{'id': 'WORKSPACE:READ', 'enable': True}], [{'id': 'ROLE:READ', 'enable': 'false'}],
                        [{'id': 'ROLE:READ', 'enable': True}, {'id': 'ROLE:READ', 'enable': False}]):
            self.call('post', base + '/permission', entries, error=True)
            self.assertEqual(directory_grants(self.user), ['ROLE:READ'])
        self.assertEqual(directory_grants(self.actor), [])
        with patch.dict(DatabaseModelManage.model_dict, {'role_model': object()}):
            self.assertEqual(directory_grants(self.user), [])
        self.call('delete', base)
        self.assertFalse(RoleUserRelation.objects.exists())
        self.assertEqual(directory_grants(self.user), [])

    def test_migration_preserves_saved_roles_without_promoting_old_members(self):
        """Run the actual role migrations alone on a separate, populated in-memory DB."""
        from importlib import import_module

        from django.db import connections
        from django.db.migrations.state import ModelState, ProjectState
        from system_manage.local_permissions import policy_kind

        alias = 'isolated_role_upgrade'
        self.assertNotIn(alias, connections.databases)
        connections.databases[alias] = {**connection.settings_dict, 'NAME': ':memory:'}
        db = connections[alias]
        try:
            self.assertEqual(db.vendor, 'sqlite')
            state = ProjectState()
            state.add_model(ModelState.from_model(User))
            with db.schema_editor() as schema:
                schema.create_model(state.apps.get_model('users', 'User'))
                name = '0007_pluginsetting_role_roleuserrelation'
                migration = import_module('system_manage.migrations.' + name).Migration(name, 'system_manage')
                state = migration.apply(state, schema)
            account = state.apps.get_model('users', 'User').objects.using(alias).create(
                username='old', nick_name='Old member', role='USER')
            historical = [{'id': 'ROLE:READ', 'enable': True}]
            role = state.apps.get_model('system_manage', 'Role').objects.using(alias).create(
                name='Historical', type='USER', permissions=historical)
            state.apps.get_model('system_manage', 'RoleUserRelation').objects.using(alias).create(
                user_id=account.pk, role_id=role.pk)
            with db.schema_editor() as schema:
                name = '0012_role_local_grants'
                migration = import_module('system_manage.migrations.' + name).Migration(name, 'system_manage')
                migration.apply(state, schema)
            kept = Role.objects.using(alias).get(pk=role.pk)
            self.assertIsNone(kept.local_grants)
            self.assertEqual(kept.permissions, historical)
            self.assertEqual(policy_kind(kept), 'legacy')
            self.assertEqual(RoleUserRelation.objects.using(alias).get(role_id=kept.pk).user_id, account.pk)
        finally:
            db.close()
            del connections[alias]
            del connections.databases[alias]

    def test_email_roundtrip_in_memory_with_no_network_transport(self):
        import secrets

        from system_manage.serializers.email_setting import EmailSettingSerializer

        sample = {
            'email_host': 'mail.example.invalid', 'email_port': 587,
            'email_host_user': 'qa@example.invalid', 'email_host_password': secrets.token_hex(10),
            'email_use_tls': True, 'email_use_ssl': False, 'from_email': 'qa@example.invalid',
        }
        self.assertEqual(EmailSettingSerializer.one(), {})
        with patch('system_manage.serializers.email_setting.EmailBackend') as transport:
            transport.return_value.open.return_value = True
            EmailSettingSerializer.Create(data=sample).update_or_save()
            transport.return_value.open.assert_called_once_with()
            transport.return_value.send_messages.assert_not_called()
        saved = EmailSettingSerializer.one()
        self.assertTrue(saved == sample, 'The isolated email settings must round-trip exactly')

    def test_workspace_reference_blocks_role_deletion(self):
        role = Role.objects.create(name='Support')
        space = Workspace.objects.create(name='Space')
        WorkspaceUserRelation.objects.create(user=self.user, workspace=space, role=str(role.id))
        self.call('delete', f'system/role/{role.id}', error=True)
        self.assertTrue(Role.objects.filter(id=role.id).exists())

    def test_oidc_disabled_until_deployment_configured(self):
        from users.serializers import oidc

        for config in (None, {'enabled': False}, {'enabled': True}):
            with self.subTest(config=config), patch.object(oidc, 'CONFIG', {'OIDC': config}):
                self.assertIsNone(oidc.provider())
                self.assertFalse(self.call('get', 'auth/setting')['oidc_enabled'])
        self.assertEqual(self.call('get', 'auth/setting')['login_methods'], ['LOCAL'])

    def test_oidc_cancellation_stops_before_identity_exchange(self):
        from urllib.parse import parse_qs, urlsplit
        from users.serializers import oidc

        cfg = {
            'enabled': True, 'issuer': 'https://id.example.invalid', 'client_id': 'fixture',
            'authorization_endpoint': 'https://id.example.invalid/authorize',
            'token_endpoint': 'https://id.example.invalid/token',
            'jwks_uri': 'https://id.example.invalid/keys',
            'redirect_uri': 'https://app.example.invalid/admin/login/oidc/callback',
            'bindings': {'synthetic-subject': self.uid},
        }
        deployment = SimpleNamespace(get={'OIDC': json.dumps(cfg)}.get, get_admin_path=lambda: '/admin')
        with patch.object(oidc, 'CONFIG', deployment), patch.object(oidc, '_subject') as exchange:
            self.assertTrue(self.call('get', 'auth/setting')['oidc_enabled'])
            self.assertEqual(oidc.provider(), cfg)
            url, browser = oidc.begin(cfg)
            params = parse_qs(urlsplit(url).query)
            self.assertEqual(params['code_challenge_method'], ['S256'])
            self.assertEqual(params['response_type'], ['code'])
            state = params['state'][0]
            with self.assertRaises(oidc.SignInDenied):
                oidc.complete(cfg, {'state': state, 'error': 'access_denied'}, browser)
            exchange.assert_not_called()
            self.assertIsNone(oidc.cache.get(oidc._transaction_key(cfg, state, browser)))
            self.assertEqual(User.objects.count(), 2)

    def test_login_options_and_saved_local_settings(self):
        options = self.call('get', 'chat_user/auth/types')
        self.assertEqual([item['value'] for item in options], ['LOCAL'])
        self.assertEqual(self.call('get', 'auth/setting')['system_options'], options)
        self.call('put', 'auth/setting', {'max_attempts': 3, 'login_methods': ['LOCAL']})
        self.assertEqual(self.call('get', 'auth/setting')['max_attempts'], 3)
        # The login module imports the unrelated application model for its chat captcha handler.
        with patch.dict(sys.modules, {'application.models': SimpleNamespace(ApplicationAccessToken=object)}):
            from users.serializers.login import LoginSerializer
            self.assertEqual(LoginSerializer.get_auth_setting()['max_attempts'], 3)
        self.call('put', 'auth/setting', {'login_methods': ['CAS']}, error=True)

    def test_system_and_chat_configuration_drafts_are_independent(self):
        for prefix, marker in (('', 'admin'), ('chat_user/', 'chat')):
            self.call('put', prefix + 'auth/CAS/info', {'config': {'marker': marker}, 'is_active': False})
            platform = prefix + ('auth/' if prefix else '') + 'platform/source'
            self.call('post', platform, {'key': 'lark', 'config': {'marker': marker}})
        for prefix, marker in (('', 'admin'), ('chat_user/', 'chat')):
            self.assertEqual(self.call('get', prefix + 'auth/CAS/detail')['config']['marker'], marker)
            platform = prefix + ('auth/' if prefix else '') + 'platform/source'
            data = self.call('get', platform)
            self.assertEqual(next(item for item in data if item['auth_type'] == 'lark')['config']['marker'], marker)
        self.assertEqual(self.call('get', 'login/auth/CAS/detail'), {})

    def test_unavailable_integrations_do_not_report_success_or_write_settings(self):
        self.call('post', 'auth/connection', {'auth_type': 'LDAP'}, error=True)
        self.call('put', 'platform/source', {'key': 'lark', 'config': {'marker': 'draft'}}, error=True)
        self.call('post', 'system/chat_user/sync/LOCAL', {}, error=True)
        self.assertEqual(PluginSetting.objects.count(), 0)

    def test_profile_reports_independent_build_and_native_capabilities(self):
        with patch.dict(os.environ, {'KLINE_EDITION': 'PE'}):
            profile = self.call('get', 'profile')
        self.assertEqual((profile['product'], profile['edition'], profile['baseline_edition']),
                         ('Kline', 'KLINE', 'CE'))
        self.assertIs(profile['license_is_valid'], False)
        self.assertCountEqual(profile['capabilities'], [
            'workspace', 'role_management', 'chat_user_management', 'authentication_settings',
            'operation_log', 'shared_resources', 'resource_management', 'appearance_settings',
        ])
        self.assertTrue(profile['rsa'])

    def test_unverified_provider_never_grants_vendor_entitlement(self):
        self.assertIsNone(DatabaseModelManage.get_model('license_is_valid'))
        for result in (None, False, 1, 'true', RuntimeError('service offline')):
            with self.subTest(result=result):
                validator = Mock(side_effect=[result])
                with patch.dict(DatabaseModelManage.model_dict, {'license_is_valid': validator}):
                    self.assertIs(self.call('get', 'profile')['license_is_valid'], False)
                validator.assert_called_once_with()

    def test_resource_preflight_enforces_original_limits(self):
        self.call('get', 'valid/user/2', error=True)
        self.call('get', 'valid/user/3', error=True)
        self.call('get', 'valid/unsupported/2', error=True)
        operation = Mock()
        with self.assertRaises(AppApiException):
            valid_license(User, 2)(operation)()
        operation.assert_not_called()
        # Keep the real at-limit check above; avoid cascading into unrelated PostgreSQL-only tables.
        with patch.object(User._default_manager, 'count', return_value=1):
            self.assertIs(self.call('get', 'valid/user/2'), True)
        for kind, count in [('application', 5), ('knowledge', 50), ('dataset', 50)]:
            with self.subTest(kind=kind), patch('system_manage.serializers.valid_serializers.apps') as registry:
                model = registry.get_model.return_value
                model._default_manager.count.return_value = count - 1
                self.assertIs(self.call('get', f'valid/{kind}/{count}'), True)
                model._default_manager.count.return_value = count
                self.call('get', f'valid/{kind}/{count}', error=True)

    def test_download_examples_and_workflow_brand(self):
        import csv
        from openpyxl import load_workbook

        directory = ROOT / 'apps' / 'knowledge' / 'template'
        for locale in ('en-us', 'zh-cn', 'zh-hant'):
            with (directory / f'csv_template_{locale}.csv').open(encoding='utf-8', newline='') as source:
                header, sample = csv.reader(source)
            self.assertEqual(len(header), 3)
            book = load_workbook(directory / f'excel_template_{locale}.xlsx', read_only=True)
            try:
                self.assertEqual(len(book.worksheets), 2)
                self.assertTrue(book.worksheets[0].title.startswith('Kline'))
                rows = list(book.worksheets[0].iter_rows(max_col=3, max_row=2, values_only=True))
                self.assertEqual(list(rows[1]), sample)
                self.assertTrue(all('Kline' in field and 'Max Knowledge Base' not in field for field in sample))
            finally:
                book.close()
        for suffix in ('', '_zh', '_zh_Hant', '_en'):
            path = ROOT / 'apps' / 'application' / 'flow' / f'default_workflow{suffix}.json'
            node = json.loads(path.read_text(encoding='utf-8'))['nodes'][0]['properties']['node_data']
            self.assertTrue(node['name'].startswith('Kline'))
            self.assertIn('Kline', node['prologue'])

    def test_display_brand_changes_only_legacy_defaults(self):
        info = resolve('/display/info', urlconf=ROUTES).func
        self.assertEqual(info.cls.get.__globals__['DISPLAY_DEFAULT']['title'], 'Kline')
        for stored, expected in [('kline', 'Kline'), ('My Support', 'My Support'), ('Custom Title', 'Custom Title')]:
            with self.subTest(stored=stored), patch.dict(info.cls.get.__globals__, {
                '_read_display_setting': lambda: {'title': stored},
                '_write_display_setting': Mock(),
            }):
                value = json.loads(info(FACTORY.get('/display/info')).content)['data']['title']
                self.assertEqual(value, expected)
                info.cls.get.__globals__['_write_display_setting'].assert_not_called()

    def test_public_display_read_and_authorized_write_are_separate(self):
        info = resolve('/display/info', urlconf=ROUTES).func
        update = resolve('/display/update', urlconf=ROUTES).func
        self.assertIsNot(info.cls, update.cls)
        self.assertTrue(update.cls.authentication_classes)
        # Do not read or write deployment files.
        with patch.dict(info.cls.get.__globals__, {
            '_read_display_setting': lambda: {'title': 'Demo'},
            '_write_display_setting': Mock(),
        }):
            self.assertEqual(json.loads(info(FACTORY.get('/display/info')).content)['data']['title'], 'Demo')
            self.assertTrue(self.call('put', 'display/update', {'title': 'New title'}))
            info.cls.get.__globals__['_write_display_setting'].assert_called_once_with({'title': 'New title'})

    def test_application_edits_keep_protected_settings_without_provider(self):
        models = SimpleNamespace(Application=object, ApplicationAccessToken=object)
        with patch.dict(sys.modules, {'application.models': models}):
            import application.serializers.application_access_token as access
            token = SimpleNamespace(
                application_id=self.uid, access_token='fixture', authentication=True,
                authentication_value={'type': 'login'}, is_active=True, access_num=10, language='en',
                white_active=False, white_list=[], show_source=False, show_exec=False, save=Mock(),
            )
            with patch.object(access, 'QuerySet') as query:
                query.return_value.get.return_value = token
                query.return_value.filter.return_value.first.return_value = token
                serializer = access.AccessTokenSerializer(data={'application_id': self.uid})
                details = serializer.edit({'show_source': True})
                self.assertNotIn('authentication_value', details)
                self.assertIs(token.authentication, True)
                self.assertEqual(token.language, 'en')
                self.assertTrue(token.show_source)
                token.save.assert_called_once_with(update_fields=['show_source', 'update_time'])
                with self.assertRaises(AppApiException):
                    serializer.edit({'access_num': 20, 'authentication': True, 'authentication_value': {}})
                self.assertEqual(token.access_num, 10)
                self.assertEqual(token.save.call_count, 1)

    def test_chat_profile_does_not_downgrade_required_login(self):
        models = SimpleNamespace(Application=object, ApplicationAccessToken=object,
                                 ChatUserType=object, ApplicationVersion=object)
        with patch.dict(sys.modules, {'application.models': models}):
            import chat.serializers.chat_authentication as chat
            with patch.object(chat, 'QuerySet') as query:
                token = SimpleNamespace(application_id=self.uid, is_active=True, authentication=False)
                query.return_value.filter.return_value.first.return_value = token
                profile = chat.AuthProfileSerializer(data={'access_token': 'fixture'})
                self.assertEqual(profile.profile(), {'authentication': False})
                token.authentication = True
                with self.assertRaises(AppApiException):
                    profile.profile()

    def test_batch_delete_rejects_entire_selection_when_admin_selected(self):
        data = {'ids': [self.uid, str(self.actor.id)]}
        with self.assertRaises(AppApiException):
            UserManageSerializer.BatchDelete(data=data).batch_delete()
        self.assertEqual(User.objects.count(), 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
