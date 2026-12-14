"""Workspace API regression and bounded-query tests. Use only a disposable Django test database."""
import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from system_manage.models.chat_user import ResourceChatUserGroupAuthorize, UserGroup
from system_manage.models.operate_log import OperateLog
from system_manage.models.workspace import Workspace, WorkspaceUserRelation
from system_manage.models.xpack import Role
from system_manage.views import workspace as views
from users.models import User


class WorkspaceQueryTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.jane = User.objects.create(username='jane', nick_name='Reviewer', role='USER')
        self.space = Workspace.objects.create(name='One')
        self.space_id = str(self.space.pk)
        self.auth = SimpleNamespace(role_list=['ADMIN'], permission_list=[])

    def api(self, view, verb='get', data=None, **kwargs):
        request = getattr(self.factory, verb)('/workspace', data=data, format='json')
        force_authenticate(request, user=self.jane, token=self.auth)
        response = view.as_view()(request, **kwargs)
        return json.loads(response.content)

    def add(self, data):
        return self.api(views.SystemWorkspaceMemberOperateView, 'post', data, workspace_id=self.space_id)

    def members(self, workspace_id, params=None, page=1, size=5):
        return self.api(views.SystemWorkspaceMemberView, data=params, workspace_id=workspace_id,
                        current_page=page, page_size=size)['data']

    def test_create_and_rename_return_selected_workspace(self):
        created = self.api(views.SystemWorkspaceView, 'post', {'name': '  Two '})['data']
        self.assertEqual(created['name'], 'Two')
        self.assertEqual(created['user_count'], 0)
        updated = self.api(views.SystemWorkspaceView, 'post', {'id': created['id'], 'name': 'Three'})
        self.assertEqual(updated['data'], {**created, 'name': 'Three'})
        for invalid in ('One', 'default', '  ', 'x' * 65):
            response = self.api(views.SystemWorkspaceView, 'post', {'id': created['id'], 'name': invalid})
            self.assertNotEqual(response['code'], 200)
        self.assertEqual(Workspace.objects.get(pk=created['id']).name, 'Three')

    def test_multi_role_payload_deduplicates_without_overcount(self):
        role = Role.objects.create(name='Auditor')
        group = {'user_ids': [str(self.jane.pk)], 'role_ids': ['USER', str(role.pk)]}
        self.assertEqual(self.add([group, group])['data'], 2)
        self.assertEqual(self.add(group)['data'], 0)
        self.assertEqual(WorkspaceUserRelation.objects.count(), 2)
        rows = self.members(self.space_id)['records']
        self.assertIn('Auditor', {row['role_name'] for row in rows})
        Workspace.objects.bulk_create([Workspace(name=f'Extra {i}') for i in range(6)])
        with self.assertNumQueries(2):
            spaces = self.api(views.SystemWorkspaceView)['data']
        self.assertEqual(next(row['user_count'] for row in spaces if row['id'] == self.space_id), 1)
        visible = self.api(views.WorkspaceByUserView)['data']
        self.assertEqual([row['id'] for row in visible], ['default', self.space_id])

    def test_invalid_batch_rejected_as_a_whole(self):
        first = {'user_ids': [str(self.jane.pk)], 'role_ids': ['USER']}
        for bad in ([{**first, 'user_ids': [str(uuid4())]}], [{**first, 'role_ids': ['ADMIN']}],
                    [{**first, 'role_ids': [str(uuid4())]}], [{'user_ids': [None]}]):
            self.assertNotEqual(self.add([first, *bad])['code'], 200)
        self.assertFalse(WorkspaceUserRelation.objects.exists())

    def test_member_page_query_count_and_distinct_search_fields(self):
        users = [self.jane] + User.objects.bulk_create([
            User(username=f'worker-{i}', nick_name=f'Assistant-{i}', role='USER') for i in range(15)
        ])
        self.add({'user_ids': [str(user.pk) for user in users]})
        with self.assertNumQueries(3):
            page = self.members(self.space_id, page=2, size=4)
        self.assertEqual((page['total'], len(page['records'])), (16, 4))
        for wid in ('default', self.space_id):
            self.assertEqual(self.members(wid, {'username': 'jane'})['total'], 1)
            self.assertEqual(self.members(wid, {'nick_name': 'jane'})['total'], 0)
            self.assertEqual(self.members(wid, {'nick_name': 'Reviewer'})['total'], 1)

    def test_post_remove_is_scoped_to_workspace(self):
        relation = WorkspaceUserRelation.objects.create(workspace=self.space, user=self.jane)
        other = Workspace.objects.create(name='Two')
        for wid in ('default', str(other.pk)):
            failed = self.api(views.SystemWorkspaceMemberOperateView, 'post', workspace_id=wid,
                              user_relation_id=str(relation.pk))
            self.assertNotEqual(failed['code'], 200)
            self.assertTrue(WorkspaceUserRelation.objects.filter(pk=relation.pk).exists())
        removed = self.api(views.SystemWorkspaceMemberOperateView, 'post', workspace_id=self.space_id,
                           user_relation_id=str(relation.pk))
        self.assertEqual(removed['code'], 200)
        self.assertFalse(WorkspaceUserRelation.objects.filter(pk=relation.pk).exists())

    def test_delete_rechecks_resources_and_preserves_relations_on_failure(self):
        WorkspaceUserRelation.objects.create(workspace=self.space, user=self.jane)
        group = UserGroup.objects.create(name='Readers')
        audit = OperateLog.objects.create(workspace_id=self.space_id)
        with patch.object(views, 'apps') as registry:
            registry.get_models.return_value = [ResourceChatUserGroupAuthorize, OperateLog]
            checked = self.api(views.SystemWorkspaceCheckView, workspace_id=self.space_id)
            self.assertTrue(checked['data']['can_delete'])
            # A new resource appears after the UI check; DELETE must check again.
            resource = ResourceChatUserGroupAuthorize.objects.create(
                workspace_id=self.space_id, resource_id=uuid4(), user_group=group,
                resource_type='APPLICATION', is_auth=True
            )
            failed = self.api(views.SystemWorkspaceDeleteView, 'delete', workspace_id=self.space_id)
            self.assertNotEqual(failed['code'], 200)
            self.assertTrue(WorkspaceUserRelation.objects.filter(workspace=self.space).exists())
            self.assertTrue(Workspace.objects.filter(pk=self.space_id).exists())
            resource.delete()
            self.assertEqual(self.api(views.SystemWorkspaceDeleteView, 'delete', workspace_id=self.space_id)['code'], 200)
            self.assertFalse(WorkspaceUserRelation.objects.filter(workspace=self.space).exists())
            self.assertTrue(OperateLog.objects.filter(pk=audit.pk).exists())
        for wid in ('not-an-id', 'default'):
            self.assertFalse(self.api(views.SystemWorkspaceCheckView, workspace_id=wid)['data']['can_delete'])
            self.assertNotEqual(self.api(views.SystemWorkspaceDeleteView, 'delete', workspace_id=wid)['code'], 200)
