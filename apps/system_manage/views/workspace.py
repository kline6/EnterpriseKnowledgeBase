# coding=utf-8
"""
@project: kline
@Author：kline
@file： workspace.py
@date：2026/12/11 18:14
@desc: 「工作空间」接口实现，支持新建、重命名、删除、成员增删与下拉列表。
       default 为系统内置工作空间，包含全部用户与资源，不可删除。
"""
from uuid import UUID

from django.apps import apps
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, Q
from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.views import APIView

from common import result
from common.auth import TokenAuth
from common.auth.authentication import has_permissions
from common.constants.permission_constants import RoleConstants
from system_manage.models.workspace import Workspace, WorkspaceUserRelation
from system_manage.models.xpack import Role, RoleType
from users.models import User

DEFAULT_WORKSPACE_ID = 'default'
DEFAULT_WORKSPACE_NAME = 'default'


def _is_default(workspace_id: str) -> bool:
    return str(workspace_id) == DEFAULT_WORKSPACE_ID


def _uuid(value):
    try:
        return UUID(str(value))
    except ValueError:
        return None


def _workspace_or_none(workspace_id, lock=False):
    pk = _uuid(workspace_id)
    if not pk:
        return None
    queryset = Workspace.objects.select_for_update() if lock else Workspace.objects.all()
    return queryset.filter(pk=pk).first()


def _deletion_blocker(workspace):
    if workspace is None:
        return '工作空间不存在'
    # Most resource tables store a string workspace_id, not a cascading foreign key.
    # Keep audit history, and check every other registered owner in one SQL round trip.
    conditions = Q()
    for model in apps.get_models():
        if model._meta.label_lower in {'system_manage.log', 'system_manage.operatelog'}:
            continue
        if any(field.name == 'workspace_id' for field in model._meta.concrete_fields):
            conditions |= Q(Exists(model._base_manager.filter(workspace_id=str(workspace.pk))))
    if not conditions or Workspace.objects.filter(conditions, pk=workspace.pk).exists():
        return '该工作空间下仍有资源或授权记录，或未能完成检查，请先核对并迁移'
    return ''


def _assignments(data):
    groups = data if isinstance(data, list) else [data]
    pairs = set()
    for group in groups:
        if not isinstance(group, dict):
            raise ValueError
        users = group.get('user_ids')
        roles = group.get('role_ids', ['USER'])
        if not isinstance(users, list) or not isinstance(roles, list) or not users or not roles:
            raise ValueError
        if len(users) * len(roles) + len(pairs) > 10000:
            raise ValueError
        for user_id in users:
            uid = _uuid(user_id)
            if not uid:
                raise ValueError
            for role_id in roles:
                if not isinstance(role_id, str):
                    raise ValueError
                if role_id not in (RoleType.USER, RoleType.WORKSPACE_MANAGE):
                    custom_id = _uuid(role_id)
                    if not custom_id:
                        raise ValueError
                    role_id = str(custom_id)
                pairs.add((uid, role_id))
    if not pairs:
        raise ValueError
    return pairs


def _member_roles(records):
    custom = {pk for row in records if (pk := _uuid(row['role_id']))}
    names = dict(RoleType.choices)
    if custom:
        names.update({str(pk): name for pk, name in Role.objects.filter(pk__in=custom).values_list('pk', 'name')})
    for row in records:
        row['role_name'] = names.get(row['role_id'], row['role_name'])


class SystemWorkspaceView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(
        methods=['GET'],
        description='获取工作空间列表',
        tags=['workspace'],
    )
    @has_permissions(RoleConstants.ADMIN)
    def get(self, request: Request):
        workspaces = [{'id': DEFAULT_WORKSPACE_ID, 'name': DEFAULT_WORKSPACE_NAME,
                       'user_count': User.objects.count()}]
        rows = Workspace.objects.annotate(
            user_count=Count('workspaceuserrelation__user_id', distinct=True,
                             filter=Q(workspaceuserrelation__user__username__isnull=False))
        ).order_by('create_time', 'pk')
        workspaces.extend(workspace.to_dict(workspace.user_count) for workspace in rows)
        return result.success(workspaces)

    @extend_schema(
        methods=['POST'],
        description='新建或重命名工作空间',
        tags=['workspace'],
    )
    @has_permissions(RoleConstants.ADMIN)
    def post(self, request: Request):
        data = request.data if isinstance(request.data, dict) else {}
        name = data.get('name')
        if not isinstance(name, str) or not name.strip():
            return result.error('工作空间名称不能为空')
        name = name.strip()
        if len(name) > Workspace._meta.get_field('name').max_length:
            return result.error('工作空间名称不能超过 64 个字符')
        workspace_id = data.get('id')
        if _is_default(workspace_id):
            return result.error('内置工作空间不支持重命名')
        if name == DEFAULT_WORKSPACE_NAME:
            return result.error('工作空间名称已存在')
        try:
            with transaction.atomic():
                if not workspace_id:
                    workspace = Workspace.objects.create(name=name)
                    return result.success(workspace.to_dict())
                workspace = _workspace_or_none(workspace_id, lock=True)
                if workspace is None:
                    return result.error('工作空间不存在')
                workspace.name = name
                workspace.save(update_fields=['name', 'update_time'])
                count = WorkspaceUserRelation.objects.filter(
                    workspace=workspace, user__username__isnull=False
                ).values('user_id').distinct().count()
                return result.success(workspace.to_dict(count))
        except IntegrityError:
            if Workspace.objects.filter(name=name).exists():
                return result.error('工作空间名称已存在')
            raise


class SystemWorkspaceDeleteView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(
        methods=['DELETE'],
        description='删除工作空间',
        tags=['workspace'],
    )
    @has_permissions(RoleConstants.ADMIN)
    def delete(self, request: Request, workspace_id: str):
        if _is_default(workspace_id):
            return result.error('内置工作空间不支持删除')
        with transaction.atomic():
            workspace = _workspace_or_none(workspace_id, lock=True)
            message = _deletion_blocker(workspace)
            if message:
                return result.error(message)
            # Django cascades membership deletion in this same transaction.
            workspace.delete()
        return result.success(True)


class SystemWorkspaceCheckView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(
        methods=['GET'],
        description='删除工作空间前的校验',
        tags=['workspace'],
    )
    @has_permissions(RoleConstants.ADMIN)
    def get(self, request: Request, workspace_id: str):
        if _is_default(workspace_id):
            return result.success({
                'can_delete': False,
                'message': '内置工作空间包含全部用户与资源，不支持删除',
            })
        message = _deletion_blocker(_workspace_or_none(workspace_id))
        return result.success({'can_delete': not message, 'message': message})


class SystemWorkspaceMemberView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(
        methods=['GET'],
        description='获取工作空间成员列表',
        tags=['workspace'],
    )
    @has_permissions(RoleConstants.ADMIN)
    def get(self, request: Request, workspace_id: str, current_page: int, page_size: int):
        if current_page < 1 or page_size < 1 or page_size > 1000:
            return result.error('分页参数无效')
        is_default = _is_default(workspace_id)
        if is_default:
            queryset = User.objects.defer('password').order_by('-create_time', 'pk')
        else:
            workspace = _workspace_or_none(workspace_id)
            if workspace is None:
                return result.error('工作空间不存在')
            queryset = WorkspaceUserRelation.objects.filter(
                workspace=workspace, user__username__isnull=False
            ).select_related('user').defer('user__password').order_by('-user__create_time', 'user_id', 'role', 'pk')
        prefix = '' if is_default else 'user__'
        for field in ('username', 'nick_name'):
            value = request.query_params.get(field)
            if value:
                queryset = queryset.filter(**{f'{prefix}{field}__icontains': value})
        total = queryset.count()
        start = (current_page - 1) * page_size
        records = []
        for item in queryset[start:start + page_size]:
            if is_default:
                user = item
                role_name = (user.role or 'USER').split(',')[0]
                row = {
                    'user_relation_id': '%s_%s' % (workspace_id, user.id),
                    'user_id': str(user.id),
                    'username': user.username,
                    'nick_name': user.nick_name,
                    'role_id': role_name,
                    'role_name': role_name,
                }
            else:
                user = item.user
                row = item.to_dict(workspace_id, user)
            row.update(email=user.email or '', is_active=user.is_active)
            records.append(row)
        _member_roles(records)
        return result.success({'records': records, 'total': total, 'current': current_page, 'size': page_size})


class SystemWorkspaceMemberOperateView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(
        methods=['POST'],
        description='批量添加工作空间成员',
        tags=['workspace'],
    )
    @has_permissions(RoleConstants.ADMIN)
    def post(self, request: Request, workspace_id: str, user_relation_id=None):
        # Both admin clients submit POST to the remove_member route.
        if user_relation_id is not None:
            return self._remove(workspace_id, user_relation_id)
        if _is_default(workspace_id):
            return result.error('内置工作空间默认包含全部用户，无需添加成员')
        try:
            pairs = _assignments(request.data)
        except ValueError:
            return result.error('请选择有效的用户和工作空间角色，单次最多添加 10000 个关联')
        users = {uid for uid, _ in pairs}
        custom = {pk for _, role in pairs if (pk := _uuid(role))}
        # Serialize batches per workspace; the composite database constraint also protects other writers.
        with transaction.atomic():
            workspace = _workspace_or_none(workspace_id, lock=True)
            if workspace is None:
                return result.error('工作空间不存在')
            if custom:
                roles = Role.objects.select_for_update().filter(pk__in=custom).exclude(type=RoleType.ADMIN)
                if set(roles.order_by('pk').values_list('pk', flat=True)) != custom:
                    return result.error('工作空间角色不存在或不可用')
            found = User.objects.select_for_update().filter(pk__in=users).order_by('pk').values_list('pk', flat=True)
            if set(found) != users:
                return result.error('用户不存在')
            existing = WorkspaceUserRelation.objects.filter(workspace=workspace, user_id__in=users)
            pairs.difference_update(existing.values_list('user_id', 'role'))
            rows = [WorkspaceUserRelation(workspace=workspace, user_id=uid, role=role) for uid, role in pairs]
            WorkspaceUserRelation.objects.bulk_create(rows, batch_size=500)
        return result.success(len(rows))

    @extend_schema(
        methods=['DELETE'],
        description='移除工作空间成员',
        tags=['workspace'],
    )
    @has_permissions(RoleConstants.ADMIN)
    def delete(self, request: Request, workspace_id: str, user_relation_id=None):
        return self._remove(workspace_id, user_relation_id)

    @staticmethod
    def _remove(workspace_id, user_relation_id):
        if _is_default(workspace_id):
            return result.error('内置工作空间的成员请通过用户管理维护')
        relation_id = _uuid(user_relation_id)
        if not relation_id:
            return result.error('成员关联不存在')
        with transaction.atomic():
            workspace = _workspace_or_none(workspace_id, lock=True)
            if workspace is None:
                return result.error('工作空间不存在')
            deleted, _ = WorkspaceUserRelation.objects.filter(pk=relation_id, workspace=workspace).delete()
        return result.success(True) if deleted else result.error('成员关联不存在')


class WorkspaceByUserView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(
        methods=['GET'],
        description='获取当前用户可见的工作空间下拉列表',
        tags=['workspace'],
    )
    def get(self, request: Request):
        workspaces = [{'id': DEFAULT_WORKSPACE_ID, 'name': DEFAULT_WORKSPACE_NAME}]
        user_id = getattr(request.user, 'id', None)
        if user_id:
            rows = Workspace.objects.filter(workspaceuserrelation__user_id=user_id).distinct()
            rows = rows.order_by('create_time', 'pk')
            workspaces.extend({'id': str(row.id), 'name': row.name} for row in rows)
        return result.success(workspaces)


class WorkspaceCurrentUserView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(
        methods=['GET'],
        description='获取新增成员时可选的工作空间列表',
        tags=['workspace'],
    )
    def get(self, request: Request):
        workspaces = [{'id': DEFAULT_WORKSPACE_ID, 'name': DEFAULT_WORKSPACE_NAME}]
        for workspace in Workspace.objects.order_by('create_time'):
            workspaces.append({'id': str(workspace.id), 'name': workspace.name})
        return result.success(workspaces)
