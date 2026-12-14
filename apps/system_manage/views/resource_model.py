# coding=utf-8
"""
@project: kline
@Author：kline
@file：resource_model.py
@date：2026/12/11 18:33
@desc: 企业版「资源管理 - 模型」分页列表的本地实现。社区版模型接口不提供分页，
       这里按默认工作区聚合模型表数据，输出前端资源管理页面需要的分页结构。
"""
import json
from uuid import UUID

from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.views import APIView

from common import result
from common.auth import TokenAuth
from common.auth.authentication import has_permissions
from common.constants.permission_constants import RoleConstants
from models_provider.models.model_management import Model
from system_manage.models.workspace import Workspace
from system_manage.serializers.resource_mapping_serializers import ResourceMappingSerializer


def _workspace_names(rows):
    # The built-in workspace has a string ID and no row in the workspace table.
    ids = set()
    for row in rows:
        try:
            ids.add(UUID(row['workspace_id']))
        except ValueError:
            continue
    return {str(key): name for key, name in Workspace.objects.filter(id__in=ids).values_list('id', 'name')}


class SystemResourceModelView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(
        methods=['GET'],
        description='资源管理-模型分页列表',
        tags=['model'],
    )
    @has_permissions(RoleConstants.ADMIN)
    def get(self, request: Request, current_page: int, page_size: int):
        if current_page < 1 or not 1 <= page_size <= 1000:
            return result.Result(code=400, message=_('Invalid pagination parameters'))
        params = request.query_params
        queryset = Model.objects.order_by('-create_time', '-id')
        name = params.get('name')
        if name:
            queryset = queryset.filter(Q(name__icontains=name) | Q(model_name__icontains=name))
        for field in ('model_type', 'model_name', 'provider'):
            if params.get(field):
                queryset = queryset.filter(**{field: params[field]})
        if params.get('create_user'):
            try:
                creator = UUID(params['create_user'])
            except ValueError:
                return result.Result(code=400, message=_('Invalid creator ID'))
            queryset = queryset.filter(user_id=creator)
        if params.get('workspace_ids'):
            try:
                workspace_ids = json.loads(params['workspace_ids'])
                if not isinstance(workspace_ids, list) or not all(isinstance(i, str) and i for i in workspace_ids):
                    raise ValueError
            except (ValueError, RecursionError):
                return result.Result(code=400, message=_('Invalid workspace IDs'))
            if workspace_ids:
                queryset = queryset.filter(workspace_id__in=workspace_ids)

        total = queryset.count()
        start = (current_page - 1) * page_size
        records = []
        if start < total:
            records = list(queryset.values(
                'id', 'name', 'provider', 'model_type', 'model_name', 'status', 'workspace_id',
                'user_id', 'create_time', 'update_time', nick_name=F('user__nick_name'), username=F('user__username'),
            )[start:start + page_size])
        names = _workspace_names(records)
        for row in records:
            row['id'] = str(row['id'])
            row['user_id'] = str(row['user_id']) if row['user_id'] else None
            row['nick_name'] = row['nick_name'] or ''
            row['username'] = row['username'] or ''
            row['workspace_name'] = names.get(row['workspace_id'], row['workspace_id'])
            row['permission_type'] = 'PRIVATE'
            for field in ('create_time', 'update_time'):
                row[field] = row[field].strftime('%Y-%m-%d %H:%M:%S') if row[field] else ''
        ResourceMappingSerializer().get_resource_count(records)
        return result.success({
            'records': records,
            'total': total,
            'current': current_page,
            'size': page_size,
        })
