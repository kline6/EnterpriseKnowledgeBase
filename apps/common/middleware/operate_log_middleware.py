# coding=utf-8
"""
@project: kline
@Author: kline
@file: operate_log_middleware.py
@date: 2026/12/11 19:46
@desc: 自动记录后台写操作，供「系统管理 - 操作日志」页面展示。
       只记录 /api/ 下的写请求，记录失败不影响业务响应。
"""
import json
import logging
from uuid import UUID

logger = logging.getLogger(__name__)

MENU_RULES = (
    ('/api/application', 'application', '智能体'),
    ('/api/workspace', 'workspace', '工作空间'),
    ('/api/knowledge', 'knowledge', '知识库'),
    ('/api/document', 'knowledge', '知识库'),
    ('/api/dataset', 'knowledge', '知识库'),
    ('/api/tool', 'tool', '工具'),
    ('/api/model', 'model', '模型'),
    ('/api/user_manage', 'user', '用户管理'),
    ('/api/user/login', 'login', '登录'),
    ('/api/login/oidc/callback', 'login', '登录'),
    ('/api/system/role', 'role', '角色管理'),
    ('/api/system/workspace', 'workspace', '工作空间'),
    ('/api/system/chat_user', 'chat_user', '对话用户'),
    ('/api/system/group', 'group', '用户组'),
    ('/api/system/auth', 'authentication', '登录认证'),
    ('/api/auth', 'authentication', '登录认证'),
    ('/api/system/resource', 'other', '资源管理'),
    ('/api/system/shared', 'other', '共享资源'),
)

METHOD_OPERATE = {
    'POST': '创建',
    'PUT': '修改',
    'PATCH': '修改',
    'DELETE': '删除',
}

SKIP_PREFIXES = (
    '/api/operate_log',
    '/api/oss',
    '/api/display',
    '/api/profile',
    '/api/chat',
    '/api/application/profile',
)


def _resolve_menu(path):
    for prefix, menu, label in MENU_RULES:
        if prefix in path:
            return menu, label
    return 'other', '其他'


def _resolve_object_name(request):
    content_type = request.META.get('CONTENT_TYPE', '')
    if 'application/json' not in content_type:
        return {}
    try:
        length = int(request.META.get('CONTENT_LENGTH') or 0)
        if not 0 < length <= 65536:
            return {}
        body = json.loads(request.body.decode('utf-8'))
    except Exception:
        return {}
    if not isinstance(body, dict):
        return {}
    name = body.get('name') or body.get('username') or body.get('nick_name') or ''
    object_id = body.get('id') or body.get('application_id') or body.get('knowledge_id') or ''
    if request.path.rstrip('/').endswith('/api/system/role'):
        name = body.get('role_name') or name
        object_id = body.get('role_id') or object_id
    data = {}
    if name:
        data['name'] = str(name)[:120]
    if object_id:
        data['id'] = str(object_id)[:64]
    return data


def _resolve_user(request):
    # DRF propagates the authenticated user to the wrapped Django request.
    user = getattr(request, 'user', None)
    return str(getattr(user, 'id', None) or '')[:64], str(getattr(user, 'username', '') or '')[:128]


def _result_metadata(response):
    if getattr(response, 'streaming', False) or 'application/json' not in response.get('Content-Type', ''):
        return {}
    try:
        if len(response.content) <= 65536:
            payload = json.loads(response.content)
            if isinstance(payload, dict):
                return payload
    except (ValueError, TypeError):
        pass
    return {}


def _workspace(request, menu, response_data, operation_object):
    kwargs = getattr(getattr(request, 'resolver_match', None), 'kwargs', {})
    workspace_id = kwargs.get('workspace_id')
    if menu == 'workspace' and not workspace_id:
        data = response_data.get('data')
        if isinstance(data, dict) and data.get('id') and data.get('name'):
            return str(data['id'])[:64], str(data['name'])[:64]
        workspace_id = operation_object.get('id')
    if not workspace_id or workspace_id == 'default':
        return 'default', 'default'
    try:
        workspace_id = str(UUID(str(workspace_id)))
    except ValueError:
        return '', ''
    from system_manage.models.workspace import Workspace

    name = Workspace.objects.filter(pk=workspace_id).values_list('name', flat=True).first()
    return workspace_id, name or workspace_id


class OperateLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        method = request.method.upper()
        path = getattr(request, 'original_api_path', request.path)
        if method not in METHOD_OPERATE or '/api/' not in path or any(prefix in path for prefix in SKIP_PREFIXES):
            return self.get_response(request)
        # DRF consumes the request stream. Inspect only small JSON payloads before it runs.
        # OIDC callback bodies contain temporary sign-in material, not audit details.
        operation_object = {} if path.endswith('/api/login/oidc/callback') else _resolve_object_name(request)
        response = self.get_response(request)
        try:
            self._record(request, response, method, path, operation_object)
        except Exception as exc:
            logger.warning('Unable to record operation log: %s', type(exc).__name__)
        return response

    def _record(self, request, response, method, path, operation_object):
        menu, menu_label = _resolve_menu(path)
        operate = METHOD_OPERATE[method]
        if path.endswith(('/user/login', '/api/login/oidc/callback')):
            operate = '登录'
        elif '/remove_member/' in path or path.endswith('/remove_member'):
            operate = '移除成员'
        elif path.endswith('/add_member'):
            operate = '添加成员'
        elif method == 'POST' and menu == 'role' and path.endswith('/permission'):
            operate = '修改'
        elif method == 'POST' and menu in ('workspace', 'role', 'group') and operation_object.get('id'):
            operate = '修改'
        user_id, user_name = _resolve_user(request)
        if not user_name and menu == 'login':
            user_name = operation_object.get('name', '')
        x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
        ip_address = (x_forwarded.split(',')[0].strip() if x_forwarded else request.META.get('REMOTE_ADDR', ''))[:64]
        payload = _result_metadata(response)
        status = str(response.status_code)
        if 200 <= response.status_code < 300 and payload.get('code') not in (None, 200, '200'):
            status = '500'
        workspace_id, workspace_name = _workspace(request, menu, payload, operation_object)

        from system_manage.models.operate_log import OperateLog

        OperateLog.objects.create(
            menu=menu,
            menu_label=menu_label,
            operate=operate,
            operation_object=operation_object,
            user_id=user_id,
            user_name=user_name,
            workspace_id=workspace_id,
            workspace_name=workspace_name,
            status=status,
            ip_address=ip_address,
            details={'path': path[:200], 'method': method},
        )
