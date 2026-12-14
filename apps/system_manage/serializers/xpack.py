# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： xpack.py
    @date：2026/12/11
    @desc: Kline 本地管理模块（用户管理、角色、对话用户、登录认证、平台来源）业务层
"""
import json

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from common.constants import permission_constants
from common.exception.app_exception import AppApiException
from common.utils.common import password_encrypt
from common.utils.rsa_util import decrypt
from system_manage.local_permissions import (DIRECTORY_IDS, DIRECTORY_POLICY, local_directory_enabled,
                                             policy_kind, require_directory_admin, reviewed_ids, validate_choices)
from system_manage.models.chat_user import ChatUser, UserGroup, UserGroupRelation
from system_manage.models.workspace import WorkspaceUserRelation
from system_manage.models.xpack import Role, RoleUserRelation, RoleType, PluginSetting
from users.models import User


def _page(queryset, current_page: int, page_size: int, serializer):
    current_page = max(int(current_page), 1)
    page_size = max(int(page_size), 1)
    total = queryset.count()
    start = (current_page - 1) * page_size
    records = [serializer(item) for item in queryset[start:start + page_size]]
    return {'total': total, 'records': records, 'current_page': current_page, 'page_size': page_size}


def _dt(value):
    return value.strftime('%Y-%m-%d %H:%M:%S') if value else ''


class RoleManageSerializer:
    """角色"""

    @staticmethod
    def get_setting(key: str, default):
        setting = PluginSetting.objects.filter(key=key).first()
        return setting.meta if setting else default

    @staticmethod
    def save_setting(key: str, meta):
        PluginSetting.objects.update_or_create(key=key, defaults={'meta': meta})

    @staticmethod
    def _role_by_id(role_id):
        try:
            return Role.objects.filter(id=role_id).first()
        except (DjangoValidationError, ValueError, TypeError):
            return None

    @staticmethod
    def builtin_roles():
        return [
            {'id': RoleType.ADMIN.value, 'role_name': str(_('系统管理员')), 'name': str(_('系统管理员')),
             'type': RoleType.ADMIN.value, 'desc': str(_('拥有全部管理权限')), 'internal': True},
            {'id': RoleType.WORKSPACE_MANAGE.value, 'role_name': str(_('工作空间管理员')), 'name': str(_('工作空间管理员')),
             'type': RoleType.WORKSPACE_MANAGE.value, 'desc': str(_('管理工作空间内全部资源')), 'internal': True},
            {'id': RoleType.USER.value, 'role_name': str(_('普通用户')), 'name': str(_('普通用户')),
             'type': RoleType.USER.value, 'desc': str(_('使用被授权的资源')), 'internal': True},
        ]

    @staticmethod
    def current_user_role_list():
        roles = RoleManageSerializer.builtin_roles()
        custom = Role.objects.all().order_by('create_time')
        for role in custom:
            roles.append({'id': str(role.id), 'role_name': role.name, 'name': role.name,
                          'type': role.type, 'desc': role.desc, 'internal': False})
        return roles

    @staticmethod
    def list():
        internal_role = RoleManageSerializer.builtin_roles()
        counts = dict(User.objects.values('role').annotate(total=Count('id')).values_list('role', 'total'))
        for role in internal_role:
            role['user_count'] = counts.get(role['id'], 0)
            role['members_read_only'] = True
        custom_role = []
        roles = Role.objects.annotate(user_count=Count('roleuserrelation')).order_by('create_time', 'id')
        for role in roles:
            role_type = role.type if role.type in (RoleType.ADMIN.value, RoleType.USER.value,
                                                   RoleType.WORKSPACE_MANAGE.value) else RoleType.USER.value
            custom_role.append({'id': str(role.id), 'role_name': role.name, 'name': role.name,
                                'type': role_type, 'desc': role.desc, 'internal': False,
                                'user_count': role.user_count, 'local_policy': policy_kind(role),
                                'create_time': _dt(role.create_time),
                                'update_time': _dt(role.update_time)})
        return {'internal_role': internal_role, 'custom_role': custom_role}

    @staticmethod
    def create(data: dict, *, actor_id=None):
        name = (data.get('role_name') or data.get('name') or '').strip()
        if not name:
            raise AppApiException(1001, _('角色名称不能为空'))
        role_type = data.get('role_type') or data.get('type') or RoleType.USER.value
        role_id = data.get('role_id') or data.get('id')
        if role_id:
            role = RoleManageSerializer._role_by_id(role_id)
            if role is None:
                raise AppApiException(1001, _('角色不存在'))
            if Role.objects.filter(name=name).exclude(id=role.id).exists():
                raise AppApiException(1001, _('角色名称已存在'))
            role.name = name
            role.save(update_fields=['name', 'update_time'])
            return {'id': str(role.id), 'role_name': role.name, 'name': role.name, 'type': role.type}
        if Role.objects.filter(name=name).exists() or name in [_('系统管理员'), _('普通用户'), _('工作空间管理员')]:
            raise AppApiException(1001, _('角色名称已存在'))
        local_grants = None
        if local_directory_enabled():
            require_directory_admin(actor_id)
            if role_type != RoleType.USER or data.get('permissions'):
                raise AppApiException(1001, _('请新建普通用户角色，再单独配置目录读取权限'))
            local_grants = []
        role = Role.objects.create(name=name, desc=data.get('desc') or '', type=role_type,
                                   permissions=data.get('permissions') or [], local_grants=local_grants)
        return {'id': str(role.id), 'role_name': role.name, 'name': role.name, 'desc': role.desc, 'type': role.type}

    @staticmethod
    @transaction.atomic
    def delete(role_id: str):
        role = Role.objects.select_for_update().filter(id=_ids([role_id])[0]).first()
        if not role:
            raise AppApiException(1001, _('角色不存在'))
        if role.is_builtin:
            raise AppApiException(1001, _('内置角色不能删除'))
        if WorkspaceUserRelation.objects.filter(role=str(role.pk)).exists():
            raise AppApiException(1001, _('工作空间成员正在使用该角色，请先移除关联'))
        role.delete()
        return True

    GROUP_LABELS = {
        'HOMEPAGE': '首页', 'KNOWLEDGE': '知识库', 'APPLICATION': '应用', 'MODEL': '模型', 'TOOL': '工具',
        'USER_MANAGEMENT': '用户管理', 'WORKSPACE': '工作空间', 'ROLE': '角色', 'CHAT_USER': '对话用户',
        'SYSTEM_SETTING': '系统设置', 'OPERATE_LOG': '操作日志', 'FOLDER': '文件夹', 'DATASET': '知识库',
        'KNOWLEDGE_DOCUMENT': '文档', 'KNOWLEDGE_PROBLEM': '问题', 'KNOWLEDGE_TERMBASE': '术语库',
        'APPLICATION_CHAT_LOG': '对话日志', 'APPLICATION_CHAT_USER': '对话用户', 'APPLICATION_ACCESS': '应用接入',
        'APPLICATION_OVERVIEW': '应用概览', 'KNOWLEDGE_HIT_TEST': '命中测试', 'KNOWLEDGE_WORKFLOW': '工作流',
        'KNOWLEDGE_TAG': '标签', 'RESOURCE': '资源', 'SHARED': '共享资源', 'AUTHORIZATION': '资源授权',
        'RESOURCE_MANAGEMENT': '资源管理', 'IMAGE': '图片', 'TEAM': '团队', 'MEMBERS': '成员',
    }
    OPERATE_LABELS = {
        'READ': '查看', 'CREATE': '新增', 'EDIT': '修改', 'DELETE': '删除', 'EXPORT': '导出', 'IMPORT': '导入',
        'PUBLISH': '发布', 'AUTH': '授权', 'SYNC': '同步', 'VECTOR': '向量化', 'SELF': '管理', 'COPY': '复制',
        'RELATION': '关联', 'TRIGGER': '触发器', 'GENERATE': '生成', 'DEBUG': '调试', 'EXECUTE': '执行',
        'BATCH_DELETE': '批量删除', 'BATCH_IMPORT': '批量导入', 'BATCH_EXPORT': '批量导出',
        'BATCH_EDIT': '批量修改', 'BATCH_CREATE': '批量新增', 'BATCH_SYNC': '批量同步', 'BATCH_VECTOR': '批量向量化',
    }

    @staticmethod
    def _label(mapping: dict, value: str) -> str:
        if not value:
            return ''
        labels = []
        for part in value.split('+'):
            if part in mapping:
                labels.append(mapping[part])
            elif part.startswith('BATCH_'):
                suffix = part[6:]
                labels.append('批量' + mapping.get(suffix, '移动' if suffix.upper() == 'MOVE' else suffix.lower()))
            elif part.startswith('RELATE'):
                suffix = part[len('RELATE'):].lstrip('_')
                labels.append('关联' + mapping.get(suffix, '查看' if suffix.upper() == 'VIEW' else suffix.lower()))
            elif part.startswith('TRIGGER'):
                suffix = part[len('TRIGGER'):].lstrip('_')
                labels.append('触发器' + mapping.get(suffix, '管理' if not suffix else suffix.lower()))
            elif part.startswith('GENERATE'):
                labels.append('生成')
            elif part.upper() == 'MOVE':
                labels.append('移动')
            else:
                labels.append(part)
        return '+'.join(labels)

    @staticmethod
    def _enabled_ids(permissions: list) -> set:
        enabled = set()
        for item in permissions or []:
            if isinstance(item, dict):
                if item.get('enable'):
                    enabled.add(str(item.get('id')))
            else:
                enabled.add(str(item))
        return enabled

    @staticmethod
    def permission_tree(enabled: list = None, *, directory=False):
        """按 PermissionConstants 枚举生成权限树（模块 -> 功能 -> 操作），标签中文化"""
        enabled_ids = RoleManageSerializer._enabled_ids(enabled)
        labels = RoleManageSerializer.GROUP_LABELS
        operates = RoleManageSerializer.OPERATE_LABELS
        modules = {}
        for member in permission_constants.PermissionConstants:
            permission = member.value
            group_value = permission.group.value
            module_name = labels.get(group_value, group_value)
            operate_value = permission.operate.value or 'SELF'
            permission_id = str(permission)
            if directory and permission_id not in DIRECTORY_IDS:
                continue
            module = modules.setdefault(group_value, {'name': module_name, 'children': []})
            feature = module['children'][0] if module['children'] else None
            if feature is None:
                feature = {'name': '', 'enable': False, 'permission': []}
                module['children'].append(feature)
            feature['permission'].append({'id': permission_id,
                                          'name': RoleManageSerializer._label(operates, operate_value),
                                          'enable': permission_id in enabled_ids})
        for module in modules.values():
            for feature in module['children']:
                feature['enable'] = bool(feature['permission']) and all(
                    item['enable'] for item in feature['permission'])
        return list(modules.values())

    @staticmethod
    def role_permission(role_id: str):
        role = RoleManageSerializer._role_by_id(role_id)
        if not role:
            builtin = {item['id']: item for item in RoleManageSerializer.builtin_roles()}
            if role_id in builtin:
                return RoleManageSerializer.permission_tree([])
            raise AppApiException(1001, _('角色不存在'))
        if policy_kind(role) == DIRECTORY_POLICY:
            return RoleManageSerializer.permission_tree(reviewed_ids(role.local_grants), directory=True)
        return RoleManageSerializer.permission_tree(role.permissions)

    @staticmethod
    @transaction.atomic
    def save_permission(role_id: str, permissions: list, *, actor_id=None):
        role = Role.objects.select_for_update().filter(pk=_ids([role_id])[0]).first()
        if not role or role.is_builtin:
            raise AppApiException(1001, _('请选择自定义角色'))
        if local_directory_enabled() or role.local_grants is not None:
            require_directory_admin(actor_id)
            if policy_kind(role) != DIRECTORY_POLICY:
                raise AppApiException(1001, _('历史角色的权限只读，请新建普通用户角色'))
            role.local_grants = validate_choices(permissions)
            role.save(update_fields=['local_grants', 'update_time'])
            return True
        role.permissions = permissions or []
        role.save(update_fields=['permissions', 'update_time'])
        return True

    @staticmethod
    def member_page(role_id: str, current_page: int, page_size: int, params=None):
        if role_id in {item['id'] for item in RoleManageSerializer.builtin_roles()}:
            users = _filter_members(User.objects.filter(role=role_id), params).order_by('create_time', 'id')
            return _page(users, current_page, page_size, lambda user: {
                'id': str(user.id), 'user_id': str(user.id), 'user_relation_id': None,
                'nick_name': user.nick_name, 'username': user.username, 'email': user.email,
                'role_id': role_id, 'workspace_name': '-', 'create_time': _dt(user.create_time),
            })
        role = RoleManageSerializer._role_by_id(role_id)
        if not role:
            raise AppApiException(1001, _('角色不存在'))
        relations = RoleUserRelation.objects.filter(role=role).select_related('user').order_by('create_time', 'id')
        queryset = _filter_members(relations, params, 'user__')
        return _page(queryset, current_page, page_size, lambda item: {
            'id': str(item.id), 'user_relation_id': str(item.id), 'user_id': str(item.user_id),
            'nick_name': item.user.nick_name, 'username': item.user.username,
            'email': item.user.email, 'role_id': str(item.role_id), 'workspace_name': '-',
            'create_time': _dt(item.create_time),
        })

    @staticmethod
    def add_member(role_id: str, members: list, *, actor_id=None):
        ids = []
        for member in members or []:
            if isinstance(member, dict):
                _check_local_workspace(member)
                ids.extend(_ids(member.get('user_ids', [member.get('user_id')])))
            else:
                ids.append(member)
        return RoleManageSerializer.set_memberships(ids, [{'role_id': role_id}], append=True, actor_id=actor_id)

    @staticmethod
    def remove_member(role_id: str, relation_id: str):
        role = RoleManageSerializer._role_by_id(role_id)
        if not role or role.is_builtin:
            raise AppApiException(1001, _('请选择自定义角色'))
        deleted, _details = RoleUserRelation.objects.filter(role=role, id=_ids([relation_id])[0]).delete()
        if not deleted:
            raise AppApiException(1001, _('角色成员不存在'))
        return True

    @staticmethod
    @transaction.atomic
    def set_memberships(ids, role_setting, append=False, *, actor_id=None):
        """Local memberships never replace the user's base role or grant workspace privileges."""
        if local_directory_enabled():
            require_directory_admin(actor_id)
        user_ids = _ids(ids)
        if not isinstance(role_setting, list) or not role_setting:
            raise AppApiException(1001, _('请选择角色'))
        role_ids = []
        for item in role_setting:
            if not isinstance(item, dict) or not isinstance(item.get('role_id'), str) or not item.get('role_id'):
                raise AppApiException(1001, _('请选择角色'))
            _check_local_workspace(item)
            role_ids.append(item['role_id'])
        users = list(User.objects.select_for_update().filter(id__in=user_ids).order_by('id'))
        if len(users) != len(user_ids):
            raise AppApiException(1001, _('用户不存在'))
        builtin_ids = {item['id'] for item in RoleManageSerializer.builtin_roles()}
        requested_base = builtin_ids.intersection(role_ids)
        if requested_base and any(requested_base != {user.role} for user in users):
            raise AppApiException(1001, _('当前角色服务不支持更改内置角色'))
        custom_ids = _ids([rid for rid in role_ids if rid not in builtin_ids], allow_empty=True)
        if Role.objects.filter(id__in=custom_ids, is_builtin=False).count() != len(custom_ids):
            raise AppApiException(1001, _('角色不存在'))
        relations = RoleUserRelation.objects.filter(user_id__in=user_ids, role__is_builtin=False)
        if not append:
            relations.exclude(role_id__in=custom_ids).delete()
        existing = {(str(uid), str(rid)) for uid, rid in relations.values_list('user_id', 'role_id')}
        RoleUserRelation.objects.bulk_create([
            RoleUserRelation(user_id=uid, role_id=rid)
            for uid in user_ids for rid in custom_ids if (uid, rid) not in existing
        ], batch_size=500)
        return True

    @staticmethod
    def attach_memberships(records):
        builtin = {item['id']: item['name'] for item in RoleManageSerializer.builtin_roles()}
        indexed = {str(item['id']): item for item in records}
        for item in records:
            label = builtin.get(item['role'], item['role'])
            workspace = 'None' if item['role'] == RoleType.ADMIN else 'default'
            item['role_name'] = [label]
            item['role_setting'] = [{'role_id': item['role'], 'workspace_ids': [workspace]}]
            item['role_workspace'] = {label: [workspace]}
        relations = RoleUserRelation.objects.filter(user_id__in=indexed).select_related('role').order_by('id')
        for relation in relations:
            record = indexed[str(relation.user_id)]
            workspace = 'None' if relation.role.type == RoleType.ADMIN else 'default'
            record['role_name'].append(relation.role.name)
            record['role_setting'].append({'role_id': str(relation.role_id), 'workspace_ids': [workspace]})
            record['role_workspace'][relation.role.name] = [workspace]


def _check_local_workspace(item):
    if item.get('workspace_ids') not in (None, [], ['None'], ['default']):
        raise AppApiException(1001, _('当前角色服务不支持按工作空间分配角色'))


def _ids(values, *, allow_empty=False, uuid=True):
    """Validate the complete selection before applying a batch operation."""
    field = serializers.UUIDField() if uuid else serializers.CharField(max_length=128)
    items = serializers.ListField(child=field, allow_empty=allow_empty).run_validation(values)
    return list(dict.fromkeys(str(value) for value in items))


def _filter_members(queryset, params, prefix=''):
    params = params or {}
    keyword = params.get('username_or_nickname')
    if keyword:
        queryset = queryset.filter(Q(**{prefix + 'username__icontains': keyword}) |
                                   Q(**{prefix + 'nick_name__icontains': keyword}))
    for field in ('username', 'nick_name'):
        if params.get(field):
            queryset = queryset.filter(**{prefix + field + '__icontains': params.get(field)})
    if params.get('source'):
        queryset = queryset.filter(**{prefix + 'source__iexact': params.get('source')})
    if params.get('is_active') not in (None, ''):
        active = serializers.BooleanField().run_validation(params.get('is_active'))
        queryset = queryset.filter(**{prefix + 'is_active': active})
    return queryset


def _chat_password(data, *, reset=False):
    from users.serializers.user import UserManageSerializer

    try:
        if 'encryptedData' in data:
            data = json.loads(decrypt(data['encryptedData']))
            if not isinstance(data, dict):
                raise ValueError
        elif data.get('encrypted'):
            data = {**data, 'password': decrypt(data.get('password'))}
    except (ValueError, TypeError, AttributeError, IndexError) as exc:
        raise AppApiException(1001, _('Invalid encrypted data')) from exc
    if reset:
        UserManageSerializer.RePasswordInstance(data=data).is_valid(raise_exception=True)
        return data['password']
    return UserManageSerializer.UserInstance().fields['password'].run_validation(data.get('password'))


class ChatUserManageSerializer:
    """对话用户"""

    @staticmethod
    def _queryset():
        relations = UserGroupRelation.objects.select_related('group').order_by('group__name', 'id')
        return ChatUser.objects.prefetch_related(
            Prefetch('usergrouprelation_set', queryset=relations, to_attr='group_relations')
        ).order_by('-create_time', 'id')

    @staticmethod
    def _item(user: ChatUser):
        groups = getattr(user, 'group_relations', None)
        if groups is None:
            groups = list(user.usergrouprelation_set.select_related('group').order_by('group__name', 'id'))
        group_ids = [str(rel.group_id) for rel in groups]
        return {
            'id': str(user.id), 'username': user.username, 'nick_name': user.nick_name,
            'email': user.email or '', 'phone': user.phone, 'source': user.source,
            'is_active': user.is_active, 'create_time': _dt(user.create_time),
            'update_time': _dt(user.update_time),
            'group_list': [{'id': str(rel.group_id), 'name': rel.group.name} for rel in groups],
            'group_ids': group_ids, 'user_group_ids': group_ids,
            'user_group_names': [rel.group.name for rel in groups],
        }

    @staticmethod
    def list_all(keyword: str = None):
        queryset = _filter_members(ChatUserManageSerializer._queryset(), {'username_or_nickname': keyword})
        return [ChatUserManageSerializer._item(item) for item in queryset[:200]]

    @staticmethod
    def page(current_page: int, page_size: int, params=None):
        queryset = _filter_members(ChatUserManageSerializer._queryset(), params)
        return _page(queryset, current_page, page_size, ChatUserManageSerializer._item)

    @staticmethod
    @transaction.atomic
    def create(data: dict):
        username = serializers.CharField(max_length=150).run_validation(data.get('username'))
        nick_name = serializers.CharField(max_length=150).run_validation(data.get('nick_name') or username)
        if ChatUser.objects.filter(username=username).exists():
            raise AppApiException(1001, _('用户名已存在'))
        if ChatUser.objects.filter(nick_name=nick_name).exists():
            raise AppApiException(1001, _('Nickname is already in use'))
        user = ChatUser.objects.create(
            username=username, nick_name=nick_name,
            email=data.get('email') or None, phone=data.get('phone') or '',
            password=password_encrypt(_chat_password(data)),
            is_active=serializers.BooleanField().run_validation(data.get('is_active', True)),
            source='LOCAL',
        )
        ChatUserManageSerializer._set_groups([str(user.id)], data.get('user_group_ids', data.get('group_ids', [])))
        return ChatUserManageSerializer._item(user)

    @staticmethod
    def _set_groups(user_ids, group_ids, append=False):
        group_ids = _ids(group_ids, allow_empty=True, uuid=False)
        if UserGroup.objects.filter(id__in=group_ids).count() != len(group_ids):
            raise AppApiException(1001, _('用户组不存在'))
        relations = UserGroupRelation.objects.filter(user_id__in=user_ids)
        if not append:
            relations.exclude(group_id__in=group_ids).delete()
        current = {(str(uid), gid) for uid, gid in relations.values_list('user_id', 'group_id')}
        UserGroupRelation.objects.bulk_create([
            UserGroupRelation(user_id=uid, group_id=gid)
            for uid in user_ids for gid in group_ids if (uid, gid) not in current
        ], batch_size=500)

    @staticmethod
    @transaction.atomic
    def update(user_id: str, data: dict):
        user = ChatUser.objects.select_for_update().filter(id=user_id).first()
        if not user:
            raise AppApiException(1001, _('用户不存在'))
        if 'nick_name' in data:
            user.nick_name = serializers.CharField(max_length=150).run_validation(data['nick_name'])
            if ChatUser.objects.filter(nick_name=user.nick_name).exclude(id=user.id).exists():
                raise AppApiException(1001, _('Nickname is already in use'))
        if 'email' in data:
            user.email = data['email'] or None
        if 'phone' in data:
            user.phone = data['phone'] or ''
        if 'is_active' in data:
            user.is_active = serializers.BooleanField().run_validation(data['is_active'])
        user.save()
        if 'user_group_ids' in data or 'group_ids' in data:
            ChatUserManageSerializer._set_groups([str(user.id)], data.get('user_group_ids', data.get('group_ids')))
        return ChatUserManageSerializer._item(user)

    @staticmethod
    def delete(user_id: str):
        return ChatUserManageSerializer.batch_delete([user_id])

    @staticmethod
    def batch_delete(ids: list):
        ChatUser.objects.filter(id__in=_ids(ids)).delete()
        return True

    @staticmethod
    def re_password(user_id: str, data: dict):
        user = ChatUser.objects.filter(id=user_id).first()
        if not user:
            raise AppApiException(1001, _('用户不存在'))
        if user.source != 'LOCAL':
            raise AppApiException(1005, _('Third-party users cannot change passwords'))
        user.password = password_encrypt(_chat_password(data, reset=True))
        user.save(update_fields=['password', 'update_time'])
        return True

    @staticmethod
    @transaction.atomic
    def batch_add_group(data: dict):
        user_ids = _ids(data.get('ids', data.get('user_ids')))
        group_ids = _ids(data.get('user_group_ids', data.get('group_ids')), uuid=False)
        append = serializers.BooleanField().run_validation(data.get('is_append', True))
        users = ChatUser.objects.select_for_update().filter(id__in=user_ids).order_by('id')
        if len(list(users.values_list('id', flat=True))) != len(user_ids):
            raise AppApiException(1001, _('用户不存在'))
        ChatUserManageSerializer._set_groups(user_ids, group_ids, append)
        return True

    @staticmethod
    def sync_types():
        return []


class UserGroupSerializer:
    """对话用户组"""

    @staticmethod
    def list():
        groups = UserGroup.objects.annotate(user_count=Count('usergrouprelation')).order_by('name')
        return [{'id': str(group.id), 'name': group.name, 'user_count': group.user_count} for group in groups]

    @staticmethod
    @transaction.atomic
    def create(data: dict):
        name = serializers.CharField(max_length=150).run_validation(data.get('name'))
        group_id = data.get('id')
        if UserGroup.objects.filter(name=name).exclude(id=group_id).exists():
            raise AppApiException(1001, _('用户组名称已存在'))
        if group_id:
            group = UserGroup.objects.select_for_update().filter(id=group_id).first()
            if not group:
                raise AppApiException(1001, _('用户组不存在'))
            group.name = name
            group.save(update_fields=['name'])
        else:
            group = UserGroup.objects.create(name=name)
        return {'id': str(group.id), 'name': group.name}

    @staticmethod
    def delete(group_id: str):
        UserGroup.objects.filter(id=group_id).delete()
        return True

    @staticmethod
    def add_member(group_id: str, user_ids: list):
        return ChatUserManageSerializer.batch_add_group({'ids': user_ids, 'user_group_ids': [group_id]})

    @staticmethod
    @transaction.atomic
    def remove_member(group_id: str, data):
        relations = UserGroupRelation.objects.filter(group_id=group_id)
        if isinstance(data, dict) and 'group_relation_ids' in data:
            ids = _ids(data['group_relation_ids'])
            relations = relations.filter(id__in=ids)
            if relations.count() != len(ids):
                raise AppApiException(1001, _('用户组成员不存在'))
        else:
            user_ids = _ids(data.get('user_ids') if isinstance(data, dict) else data)
            relations = relations.filter(user_id__in=user_ids)
        relations.delete()
        return True

    @staticmethod
    def member_page(group_id: str, current_page: int, page_size: int, params=None):
        queryset = UserGroupRelation.objects.filter(group_id=group_id).select_related('user').order_by('id')
        queryset = _filter_members(queryset, params, 'user__')
        return _page(queryset, current_page, page_size, lambda rel: {
            'id': str(rel.user_id), 'user_id': str(rel.user_id), 'username': rel.user.username,
            'user_group_relation_id': str(rel.id), 'group_id': str(rel.group_id),
            'nick_name': rel.user.nick_name, 'email': rel.user.email or '', 'phone': rel.user.phone,
            'source': rel.user.source, 'is_active': rel.user.is_active,
            'create_time': _dt(rel.user.create_time), 'update_time': _dt(rel.user.update_time),
        })


AUTH_TYPES = ['LDAP', 'CAS', 'OIDC', 'OAuth2', 'SAML2']


class AuthSettingSerializer:
    """Local settings and drafts. A saved configuration is not a working SSO adapter."""

    DEFAULT_SETTING = {
        'default_value': 'LOCAL',
        'max_attempts': 1,
        'failed_attempts': 5,
        'lock_time': 10,
        'role_id': 'USER',
        'workspace_id': 'default',
        'permission': 'NOT_AUTH',
        'login_methods': ['LOCAL'],
    }

    @staticmethod
    def options():
        return [{'value': 'LOCAL', 'label': str(_('本地登录'))}]

    @staticmethod
    def detail(auth_type: str, chat=False):
        prefix = 'chat_auth_' if chat else 'auth_'
        stored = RoleManageSerializer.get_setting(prefix + auth_type, {})
        if not isinstance(stored, dict) or not isinstance(stored.get('config'), dict):
            return {}
        return {**stored, 'is_active': False}

    @staticmethod
    def save(auth_type: str, data: dict, chat=False):
        if not isinstance(data, dict) or not isinstance(data.get('config'), dict):
            raise AppApiException(1001, _('请填写认证配置'))
        if data.get('is_active'):
            raise AppApiException(1001, _('未安装对应登录服务，无法启用。请关闭启用开关后保存配置。'))
        prefix = 'chat_auth_' if chat else 'auth_'
        RoleManageSerializer.save_setting(prefix + auth_type, {**data, 'auth_type': auth_type, 'is_active': False})
        return True

    @staticmethod
    def setting():
        stored = RoleManageSerializer.get_setting('auth_setting', {}) or {}
        merged = dict(AuthSettingSerializer.DEFAULT_SETTING)
        merged.update({key: stored[key] for key in merged if stored.get(key) is not None})
        for key in ('max_attempts', 'failed_attempts', 'lock_time'):
            if type(merged[key]) is not int or merged[key] < (1 if key == 'lock_time' else -1):
                merged[key] = AuthSettingSerializer.DEFAULT_SETTING[key]
        merged.update(default_value='LOCAL', login_methods=['LOCAL'],
                      auth_types=AuthSettingSerializer.options(), system_options=AuthSettingSerializer.options())
        return merged

    @staticmethod
    def save_setting(data: dict):
        if not isinstance(data, dict):
            raise AppApiException(1001, _('请填写登录配置'))
        if data.get('login_methods', ['LOCAL']) != ['LOCAL'] or data.get('default_value', 'LOCAL') != 'LOCAL':
            raise AppApiException(1001, _('当前仅支持本地登录'))
        merged = AuthSettingSerializer.setting()
        merged.update({key: value for key, value in data.items() if key in AuthSettingSerializer.DEFAULT_SETTING})
        for key in ('max_attempts', 'failed_attempts'):
            merged[key] = serializers.IntegerField(min_value=-1, max_value=10).run_validation(merged[key])
        merged['lock_time'] = serializers.IntegerField(min_value=1, max_value=1440).run_validation(merged['lock_time'])
        stored = {key: merged[key] for key in AuthSettingSerializer.DEFAULT_SETTING}
        RoleManageSerializer.save_setting('auth_setting', stored)
        return True

    @staticmethod
    def connection(data: dict):
        raise AppApiException(1001, _('未安装对应认证服务，未执行连接测试'))


class PlatformsSourceSerializer:
    """Keep system and chat platform drafts separate; never infer a valid connection from form fields."""

    SCAN_PLATFORMS = ('wecom', 'dingtalk', 'lark')

    @staticmethod
    def _load(chat=False) -> dict:
        key = 'chat_scan_platforms' if chat else 'scan_platforms'
        return RoleManageSerializer.get_setting(key, {}) or {}

    @staticmethod
    def get(chat=False) -> list:
        stored = PlatformsSourceSerializer._load(chat)
        return [
            {'auth_type': key, 'is_valid': False, 'is_active': False,
             'config': (stored.get(key) or {}).get('config') or {}}
            for key in PlatformsSourceSerializer.SCAN_PLATFORMS
        ]

    @staticmethod
    def _key_of(data: dict) -> str:
        key = (data or {}).get('key') or (data or {}).get('auth_type')
        if key not in PlatformsSourceSerializer.SCAN_PLATFORMS:
            raise AppApiException(1001, _('不支持的扫码登录平台'))
        return key

    @staticmethod
    @transaction.atomic
    def save(data: dict, chat=False):
        key = PlatformsSourceSerializer._key_of(data)
        if data.get('isActive', data.get('is_active', False)):
            raise AppApiException(1001, _('未接入扫码登录服务，无法启用'))
        config = data.get('config') or data.get('meta') or {}
        if not isinstance(config, dict):
            raise AppApiException(1001, _('请填写平台配置'))
        name = 'chat_scan_platforms' if chat else 'scan_platforms'
        setting, _created = PluginSetting.objects.select_for_update().get_or_create(key=name)
        setting.meta = {**setting.meta, key: {'is_valid': False, 'is_active': False, 'config': config}}
        setting.save(update_fields=['meta', 'update_time'])
        return True

    @staticmethod
    def validate(data: dict) -> bool:
        PlatformsSourceSerializer._key_of(data)
        raise AppApiException(1001, _('未接入扫码登录服务，未执行连接测试'))
