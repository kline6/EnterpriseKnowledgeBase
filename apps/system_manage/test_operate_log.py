"""Regression tests for the operation-log UI contract, using a disposable Django test database."""
import io
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode

from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIRequestFactory, force_authenticate

from common import result
from common.constants.permission_constants import PermissionConstants
from common.middleware.operate_log_middleware import OperateLogMiddleware
from common.middleware.resource_alias_middleware import ResourceAliasMiddleware
from system_manage.models.operate_log import OperateLog
from system_manage.models.workspace import Workspace
from system_manage.models.xpack import PluginSetting
from system_manage.views import operate_log as views
from system_manage.views.workspace import SystemWorkspaceView
from users.models import User


class OperationLogTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.actor = User.objects.create(username='operator', nick_name='Reviewer', role='ADMIN')
        self.auth = SimpleNamespace(role_list=['ADMIN'], permission_list=[])

    def api(self, view, verb='get', query=None, data=None, **kwargs):
        url = '/admin/api/operate_log?' + urlencode(query or {})
        request = getattr(self.factory, verb)(url, data=data, format='json')
        force_authenticate(request, user=self.actor, token=self.auth)
        response = view.as_view()(request, **kwargs)
        if 'application/json' in response['Content-Type']:
            return json.loads(response.content)
        return response

    def page(self, query=None):
        return self.api(views.OperateLogView, query=query, current_page=1, page_size=10)['data']

    def test_enum_comparison_and_permission_based_read(self):
        read = PermissionConstants.OPERATION_LOG_READ
        self.assertEqual(read, read)
        self.assertNotEqual(read, PermissionConstants.OPERATION_LOG_EXPORT)
        self.assertEqual(read, str(read.value))
        self.auth = SimpleNamespace(role_list=[], permission_list=[PermissionConstants.OPERATION_LOG_EXPORT, read])
        self.assertEqual(self.page()['total'], 0)

    def test_end_date_includes_full_local_day_and_stable_time_fields(self):
        start = timezone.make_aware(datetime(2026, 12, 2))
        for stamp in (start - timedelta(seconds=1), start, start + timedelta(days=1, microseconds=-1),
                      start + timedelta(days=1)):
            log = OperateLog.objects.create(menu='workspace', user_name='operator')
            OperateLog.objects.filter(pk=log.pk).update(operate_time=stamp)
        page = self.page({'start_time': '2026-12-02', 'end_time': '2026-12-02'})
        self.assertEqual(page['total'], 2)
        row = page['records'][0]
        self.assertEqual(row['status'], 200)
        self.assertEqual(row['operate_time'], '2026-12-02 23:59:59')
        self.assertTrue(row['create_time'].startswith('2026-12-02T23:59:59'))
        self.assertEqual(row['user']['username'], 'operator')

    def test_status_groups_and_menu_deduplication(self):
        for code in ('200', '204', '400', '500', '1003'):
            OperateLog.objects.create(menu='tool', menu_label='Tools', status=code)
        self.assertEqual(self.page({'status': '500'})['total'], 3)
        self.assertEqual(self.page({'status': '200'})['total'], 2)
        with self.assertNumQueries(1):
            menus = self.api(views.OperateLogMenuView)['data']
        self.assertEqual(sum(row['menu'] == 'tool' for row in menus), 1)

    def test_aliased_request_records_actor_and_business_status(self):
        app = ResourceAliasMiddleware(OperateLogMiddleware(SystemWorkspaceView.as_view()))
        for status in ('200', '500'):
            request = self.factory.post('/admin/api/system/workspace', {'name': 'Alpha'}, format='json')
            force_authenticate(request, user=self.actor, token=self.auth)
            self.assertEqual(app(request).status_code, 200)
            entry = OperateLog.objects.filter(status=status).get()
            self.assertEqual((entry.user_id, entry.user_name), (str(self.actor.pk), self.actor.username))
            self.assertEqual((entry.menu, entry.operation_object), ('workspace', {'name': 'Alpha'}))
            self.assertEqual(entry.details['path'], '/admin/api/system/workspace')
            if status == '200':
                self.assertEqual(entry.workspace_id, str(Workspace.objects.get(name='Alpha').pk))
                self.assertEqual(entry.workspace_name, 'Alpha')

    def test_ui_group_and_role_posts_are_not_all_creations(self):
        # Match the role dialog's role_name/role_id payload and JSON-array policy editor.
        cases = [
            ('role', {'role_name': 'Review', 'role_type': 'USER'}, '创建', {'name': 'Review'}),
            ('role', {'role_name': 'Support', 'role_id': 'r'}, '修改', {'id': 'r', 'name': 'Support'}),
            ('role/r/permission', [{'id': 'ROLE:READ', 'enable': True}], '修改', {}),
            ('role/r/add_member', {'members': []}, '添加成员', {}),
            ('group', {'name': 'Support'}, '创建', {'name': 'Support'}),
            ('group', {'name': 'Team', 'id': 'g'}, '修改', {'id': 'g', 'name': 'Team'}),
            ('group/g/remove_member', {'group_relation_ids': ['m']}, '移除成员', {}),
        ]
        for suffix, body, action, obj in cases:
            with self.subTest(suffix=suffix, action=action):
                request = self.factory.post('/admin/api/system/' + suffix, body, format='json')
                request.user = self.actor
                OperateLogMiddleware(lambda _: result.success(True))(request)
                entry = OperateLog.objects.filter(details__path=request.path).latest('operate_time')
                self.assertEqual((entry.operate, entry.operation_object), (action, obj))
                self.assertEqual(entry.user_id, str(self.actor.pk))

    def test_saving_retention_requires_valid_whole_days(self):
        for value in (True, 0, -1, '30', 1.2, 100001):
            response = self.api(views.OperateLogCleanTimeView, 'post', data={'clean_time': value})
            self.assertNotEqual(response['code'], 200)
        self.assertFalse(PluginSetting.objects.filter(pk=views.CLEAN_TIME_KEY).exists())
        self.api(views.OperateLogCleanTimeView, 'post', data={'clean_time': 30})
        self.assertEqual(self.api(views.OperateLogCleanTimeView)['data'], 30)

    def test_export_obeys_filters_and_preserves_literal_names(self):
        OperateLog.objects.create(menu='tool', user_name='Alice', operation_object={'name': '=literal'})
        OperateLog.objects.create(menu='workspace', user_name='Bob')
        response = self.api(views.OperateLogExportView, 'post', query={'menu': '["tool"]'})
        workbook = load_workbook(io.BytesIO(response.content), read_only=True)
        try:
            rows = list(workbook.active.rows)
            self.assertEqual(len(rows), 2)
            self.assertEqual((rows[1][2].value, rows[1][2].data_type), ('=literal', 's'))
            self.assertEqual(rows[1][3].value, 'Alice')
        finally:
            workbook.close()

    def test_logging_error_does_not_replace_business_response(self):
        response = result.success(True)
        request = self.factory.post('/admin/api/system/role', {'name': 'Editor'}, format='json')
        with patch.object(OperateLog.objects, 'create', side_effect=RuntimeError('offline')):
            with self.assertLogs('common.middleware.operate_log_middleware', level='WARNING'):
                self.assertIs(OperateLogMiddleware(lambda _: response)(request), response)
