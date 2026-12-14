"""Regression checks for the admin resource pages, using Django's test database only."""
import json
from types import SimpleNamespace

from django.test import RequestFactory, SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from common.constants.permission_constants import RoleConstants
from common.middleware.resource_alias_middleware import ResourceAliasMiddleware
from models_provider.models import Model
from system_manage.models.resource_mapping import ResourceMapping
from system_manage.models.workspace import Workspace
from system_manage.views.resource_model import SystemResourceModelView
from users.models import User


class ResourceAliasTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = ResourceAliasMiddleware(lambda request: request)

    def test_mapping_lists_both_directions(self):
        for prefix in ('resource', 'shared'):
            for direction in ('mapping_resource', 'resource_mapping'):
                with self.subTest(prefix=prefix, direction=direction):
                    tail = f'{direction}/MODEL/model-id/1/20'
                    path = f'/console/api/system/{prefix}/{tail}'
                    request = self.middleware(self.factory.get(path))
                    self.assertEqual(request.path_info, f'/console/api/workspace/default/{tail}')
                    self.assertEqual(request.original_api_path, path)

    def test_tool_list_defaults_and_query_cache(self):
        for prefix in ('resource', 'shared', 'shared/workspace/default'):
            for suffix in ('', '/1/20', '/tool_list'):
                with self.subTest(prefix=prefix, suffix=suffix):
                    request = self.factory.get(f'/admin/api/system/{prefix}/tool{suffix}?name=A%26B&tag=a&tag=b')
                    self.assertNotIn('scope', request.GET)
                    self.middleware(request)
                    self.assertEqual(request.GET['scope'], 'WORKSPACE')
                    self.assertEqual(request.GET['folder_id'], 'default')
                    self.assertEqual(request.GET['name'], 'A&B')
                    self.assertEqual(request.GET.getlist('tag'), ['a', 'b'])
                    self.assertIn('scope=WORKSPACE', request.META['QUERY_STRING'])

    def test_explicit_query_and_detail_are_untouched(self):
        path = '/admin/api/system/resource/tool'
        request = self.middleware(self.factory.get(path + '/1/20?scope=SHARED&folder_id=mine'))
        self.assertEqual(request.GET.getlist('scope'), ['SHARED'])
        self.assertEqual(request.GET.getlist('folder_id'), ['mine'])
        detail = self.middleware(self.factory.get(path + '/tool-id'))
        self.assertEqual(dict(detail.GET), {})

    def test_folder_and_application_import_have_different_casing(self):
        base = '/admin/api/system/resource/application/folder'
        folder = self.middleware(self.factory.get(base))
        self.assertEqual(folder.path_info, '/admin/api/workspace/default/APPLICATION/folder')
        upload = self.middleware(self.factory.post(base + '/default/import'))
        self.assertEqual(upload.path_info, '/admin/api/workspace/default/application/folder/default/import')

    def test_deployment_prefix_and_workspace_boundary(self):
        path = '/custom/api/system/workspace'
        request = self.middleware(self.factory.get(path + '/default/check', SCRIPT_NAME='/proxy'))
        self.assertEqual(request.path, '/proxy/custom/api/workspace/default/check')
        self.assertEqual(request.path_info, '/custom/api/workspace/default/check')
        self.assertEqual(request.META['PATH_INFO'], request.path_info)
        self.assertIsNone(self.middleware._rewrite(path + '_report'))

    def test_model_page_keeps_its_dedicated_view(self):
        path = '/admin/api/system/resource/model'
        self.assertIsNone(self.middleware._rewrite(path + '/1/20'))
        self.assertEqual(self.middleware._rewrite(path + '/model_list'), '/admin/api/workspace/default/model_list')
        self.assertEqual(self.middleware._rewrite(path + '/id/meta'), '/admin/api/workspace/default/model/id/meta')


class ResourceModelPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create(username='owner', nick_name='Owner', role='ADMIN')
        cls.workspace = Workspace.objects.create(name='Studio')
        cls.model = Model.objects.create(name='Vision', provider='demo', model_type='IMAGE', model_name='base',
                                         user=cls.owner, workspace_id=str(cls.workspace.id), credential='excluded')
        Model.objects.create(name='Chat', provider='demo', model_type='LLM', model_name='basic')
        ResourceMapping.objects.create(source_type='APPLICATION', source_id='app-id',
                                       target_type='MODEL', target_id=str(cls.model.id))

    def fetch(self, page=1, size=20, **params):
        request = APIRequestFactory().get(f'/admin/api/system/resource/model/{page}/{size}', params)
        auth = SimpleNamespace(role_list=[str(RoleConstants.ADMIN.value)], permission_list=[])
        force_authenticate(request, user=self.owner, token=auth)
        response = SystemResourceModelView.as_view()(request, current_page=page, page_size=size)
        return json.loads(response.content)

    def test_names_reference_count_and_missing_owner_in_bounded_queries(self):
        with self.assertNumQueries(4):
            result = self.fetch()
        self.assertEqual(result['code'], 200)
        data = result['data']
        self.assertEqual(data['total'], 2)
        rows = {row['name']: row for row in data['records']}
        self.assertEqual(rows['Vision']['nick_name'], 'Owner')
        self.assertEqual(rows['Vision']['workspace_name'], 'Studio')
        self.assertEqual(rows['Vision']['resource_count'], 1)
        self.assertNotIn('credential', rows['Vision'])
        self.assertEqual(rows['Chat']['nick_name'], '')
        self.assertEqual(rows['Chat']['workspace_name'], 'default')
        self.assertEqual(rows['Chat']['resource_count'], 0)

    def test_owner_workspace_and_case_insensitive_filters(self):
        for query in ({'create_user': str(self.owner.id)}, {'name': 'vision'},
                      {'workspace_ids': json.dumps([str(self.workspace.id)])}, {'model_type': 'IMAGE'}):
            with self.subTest(query=query):
                data = self.fetch(**query)['data']
                self.assertEqual(data['total'], 1)
                self.assertEqual(data['records'][0]['id'], str(self.model.id))
        self.assertEqual(self.fetch(workspace_ids='["default"]')['data']['records'][0]['name'], 'Chat')
        self.assertEqual(self.fetch(create_user='', model_type='', workspace_ids='[]')['data']['total'], 2)

    def test_invalid_paging_and_filters_are_reported_before_querying(self):
        for params in ({'page': 0}, {'size': 0}, {'size': 1001}, {'create_user': 'invalid'},
                       {'workspace_ids': '{'}, {'workspace_ids': '"default"'}, {'workspace_ids': '[null]'}):
            with self.subTest(params=params), self.assertNumQueries(0):
                self.assertEqual(self.fetch(**params)['code'], 400)
