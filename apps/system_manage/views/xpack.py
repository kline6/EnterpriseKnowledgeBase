# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： xpack.py
    @date：2026/12/11
    @desc: Kline 本地管理接口：用户管理辅助、角色、对话用户、登录认证、平台来源
"""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.views import APIView

from common.auth.authenticate import TokenAuth
from common.auth.authentication import get_is_permissions, has_permissions
from common.constants.permission_constants import PermissionConstants, RoleConstants
from common.database_model_manage.database_model_manage import DatabaseModelManage
from common.exception.app_exception import AppApiException, AppUnauthorizedFailed
from common.result import result
from system_manage.local_permissions import local_directory_enabled
from system_manage.serializers.xpack import (AUTH_TYPES, AuthSettingSerializer, ChatUserManageSerializer,
                                             PlatformsSourceSerializer, RoleManageSerializer, UserGroupSerializer)


class RoleListCurrentUserView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="当前用户可选的角色列表")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.ROLE_READ,
                     PermissionConstants.USER_CREATE,
                     PermissionConstants.USER_EDIT,
                     PermissionConstants.WORKSPACE_READ,
                     PermissionConstants.WORKSPACE_ADD_MEMBER,
                     PermissionConstants.LOGIN_AUTH_READ)
    def get(self, request: Request):
        return result.success(RoleManageSerializer.current_user_role_list())


class BatchRoleView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="批量设置用户角色")
    @has_permissions(RoleConstants.ADMIN, PermissionConstants.USER_EDIT)
    def post(self, request: Request):
        if DatabaseModelManage.get_model('workspace_user_role_mapping'):
            raise AppApiException(1001, '请通过已配置的角色服务管理工作空间角色')
        data = request.data
        if not isinstance(data, dict):
            raise AppApiException(1001, '请选择用户和角色')
        setting = data.get('role_setting')
        if setting is None:
            role_ids = serializers.ListField(child=serializers.CharField(), allow_empty=False).run_validation(
                data.get('role_ids'))
            setting = [{'role_id': role_id} for role_id in role_ids]
        append = serializers.BooleanField().run_validation(data.get('is_append', True))
        return result.success(RoleManageSerializer.set_memberships(
            data.get('ids'), setting, append, actor_id=request.user.pk))


class RoleView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="角色列表")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.ROLE_READ)
    def get(self, request: Request):
        return result.success(RoleManageSerializer.list())

    @extend_schema(summary="创建角色")
    def post(self, request: Request):
        edit = request.data.get('role_id') or request.data.get('id')
        permission = PermissionConstants.ROLE_EDIT if edit else PermissionConstants.ROLE_CREATE
        if not get_is_permissions(request)(RoleConstants.ADMIN, permission):
            raise AppUnauthorizedFailed(403, '无权执行该操作')
        return result.success(RoleManageSerializer.create(request.data, actor_id=request.user.pk))


class RoleOperateView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="删除角色")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.ROLE_DELETE)
    def delete(self, request: Request, role_id: str):
        return result.success(RoleManageSerializer.delete(role_id))


class RoleTemplateView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="角色权限模板")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.ROLE_READ)
    def get(self, request: Request, role_type: str):
        return result.success(RoleManageSerializer.permission_tree([], directory=local_directory_enabled()))


class RolePermissionView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="获取角色权限")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.ROLE_READ)
    def get(self, request: Request, role_id: str):
        return result.success(RoleManageSerializer.role_permission(role_id))

    @extend_schema(summary="保存角色权限")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.ROLE_EDIT)
    def post(self, request: Request, role_id: str):
        data = request.data
        permissions = data.get('permissions') if isinstance(data, dict) else data
        return result.success(RoleManageSerializer.save_permission(role_id, permissions, actor_id=request.user.pk))


class RoleMemberPageView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="角色成员分页列表")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.ROLE_READ)
    def get(self, request: Request, role_id: str, current_page: int, page_size: int):
        return result.success(RoleManageSerializer.member_page(role_id, current_page, page_size, request.query_params))


class RoleAddMemberView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="新增角色成员")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.ROLE_ADD_MEMBER)
    def post(self, request: Request, role_id: str):
        data = request.data or {}
        members = data.get('members') or data.get('user_ids') or []
        return result.success(RoleManageSerializer.add_member(role_id, members, actor_id=request.user.pk))


class RoleRemoveMemberView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="删除角色成员")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.ROLE_REMOVE_MEMBER)
    def delete(self, request: Request, role_id: str, user_relation_id: str):
        return result.success(RoleManageSerializer.remove_member(role_id, user_relation_id))


class ChatUserListView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="对话用户全部列表")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.CHAT_USER_READ,
                     PermissionConstants.USER_GROUP_ADD_MEMBER)
    def get(self, request: Request):
        keyword = request.query_params.get('username') or request.query_params.get('nick_name')
        return result.success(ChatUserManageSerializer.list_all(keyword))


class ChatUserManagePageView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="对话用户分页列表")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.CHAT_USER_READ)
    def get(self, request: Request, current_page: int, page_size: int):
        return result.success(ChatUserManageSerializer.page(current_page, page_size, request.query_params))


class ChatUserView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="创建对话用户")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.CHAT_USER_CREATE)
    def post(self, request: Request):
        return result.success(ChatUserManageSerializer.create(request.data))


class ChatUserOperateView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="编辑对话用户")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.CHAT_USER_EDIT)
    def put(self, request: Request, user_id: str):
        return result.success(ChatUserManageSerializer.update(user_id, request.data))

    @extend_schema(summary="删除对话用户")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.CHAT_USER_DELETE)
    def delete(self, request: Request, user_id: str):
        return result.success(ChatUserManageSerializer.delete(user_id))


class ChatUserPasswordView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="重置对话用户密码")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.CHAT_USER_EDIT)
    def put(self, request: Request, user_id: str):
        return result.success(ChatUserManageSerializer.re_password(user_id, request.data))


class ChatUserBatchAddGroupView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="对话用户批量设置用户组")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.CHAT_USER_GROUP)
    def post(self, request: Request):
        return result.success(ChatUserManageSerializer.batch_add_group(request.data or {}))


class ChatUserBatchDeleteView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="对话用户批量删除")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.CHAT_USER_DELETE)
    def post(self, request: Request):
        return result.success(ChatUserManageSerializer.batch_delete(request.data or []))


class ChatUserSyncTypesView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="对话用户同步类型")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.CHAT_USER_SYNC)
    def get(self, request: Request):
        return result.success(ChatUserManageSerializer.sync_types())


class ChatUserSyncView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="同步对话用户")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.CHAT_USER_SYNC)
    def post(self, request: Request, sync_type: str):
        raise AppApiException(1001, '当前未配置可用的用户同步服务')


class UserGroupView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="用户组列表")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.USER_GROUP_READ,
                     PermissionConstants.CHAT_USER_GROUP,
                     PermissionConstants.CHAT_USER_CREATE,
                     PermissionConstants.CHAT_USER_EDIT)
    def get(self, request: Request):
        return result.success(UserGroupSerializer.list())

    @extend_schema(summary="创建用户组")
    def post(self, request: Request):
        permission = PermissionConstants.USER_GROUP_EDIT if request.data.get('id') else PermissionConstants.USER_GROUP_CREATE
        if not get_is_permissions(request)(RoleConstants.ADMIN, permission):
            raise AppUnauthorizedFailed(403, '无权执行该操作')
        return result.success(UserGroupSerializer.create(request.data))


class UserGroupOperateView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="删除用户组")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.USER_GROUP_DELETE)
    def delete(self, request: Request, user_group_id: str):
        return result.success(UserGroupSerializer.delete(user_group_id))


class UserGroupAddMemberView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="用户组添加成员")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.USER_GROUP_ADD_MEMBER)
    def post(self, request: Request, user_group_id: str):
        data = request.data or {}
        user_ids = data.get('user_ids') if isinstance(data, dict) else data
        return result.success(UserGroupSerializer.add_member(user_group_id, user_ids or []))


class UserGroupRemoveMemberView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="用户组移除成员")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.USER_GROUP_REMOVE_MEMBER)
    def post(self, request: Request, user_group_id: str):
        return result.success(UserGroupSerializer.remove_member(user_group_id, request.data))


class UserGroupMemberPageView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="用户组成员分页列表")
    @has_permissions(RoleConstants.ADMIN,
                     PermissionConstants.USER_GROUP_READ)
    def get(self, request: Request, user_group_id: str, current_page: int, page_size: int):
        return result.success(UserGroupSerializer.member_page(user_group_id, current_page, page_size,
                                                             request.query_params))


class AuthTypesView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="可用登录方式")
    def get(self, request: Request):
        return result.success(AuthSettingSerializer.options())


class AuthSettingView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(summary="登录认证设置")
    @has_permissions(RoleConstants.ADMIN, PermissionConstants.LOGIN_AUTH_READ)
    def get(self, request: Request):
        from users.serializers.oidc import provider
        return result.success({**AuthSettingSerializer.setting(), 'oidc_enabled': provider() is not None})

    @extend_schema(summary="保存登录认证设置")
    @has_permissions(RoleConstants.ADMIN, PermissionConstants.LOGIN_AUTH_EDIT)
    def put(self, request: Request):
        if DatabaseModelManage.get_model('auth_setting'):
            raise AppApiException(1001, '请通过已配置的认证服务管理登录设置')
        return result.success(AuthSettingSerializer.save_setting(request.data))


class AuthConfigView(APIView):
    authentication_classes = [TokenAuth]
    chat = False

    def check_permissions(self, request):
        super().check_permissions(request)
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            permission = PermissionConstants.CHAT_USER_AUTH_READ if self.chat else PermissionConstants.LOGIN_AUTH_READ
        else:
            permission = PermissionConstants.CHAT_USER_AUTH_EDIT if self.chat else PermissionConstants.LOGIN_AUTH_EDIT
        if not get_is_permissions(request)(RoleConstants.ADMIN, permission):
            raise AppUnauthorizedFailed(403, '无权执行该操作')


class AuthDetailView(AuthConfigView):
    @extend_schema(summary="认证方式配置详情")
    def get(self, request: Request, auth_type: str):
        if auth_type not in AUTH_TYPES:
            raise AppApiException(1001, '不支持的认证方式')
        return result.success(AuthSettingSerializer.detail(auth_type, self.chat))


class AuthInfoView(AuthConfigView):
    @extend_schema(summary="保存认证方式配置")
    def put(self, request: Request, auth_type: str):
        if auth_type not in AUTH_TYPES:
            raise AppApiException(1001, '不支持的认证方式')
        return result.success(AuthSettingSerializer.save(auth_type, request.data, self.chat))


class AuthConnectionView(AuthConfigView):
    @extend_schema(summary="认证方式连通性测试")
    def post(self, request: Request):
        return result.success(AuthSettingSerializer.connection(request.data or {}))


class LoginAuthDetailView(APIView):
    authentication_classes = []

    @extend_schema(summary="登录页获取当前可用的公开认证配置")
    def get(self, request: Request, auth_type: str):
        # No SSO callback is installed in this local provider. Drafts belong to the settings page only.
        return result.success({})


class PlatformSourceView(AuthConfigView):
    """扫码登录平台配置：企业微信 / 钉钉 / 飞书"""

    @extend_schema(summary="扫码登录平台配置列表")
    def get(self, request: Request):
        return result.success(PlatformsSourceSerializer.get(self.chat))

    @extend_schema(summary="保存扫码登录平台配置")
    def post(self, request: Request):
        return result.success(PlatformsSourceSerializer.save(request.data, self.chat))

    @extend_schema(summary="扫码登录平台连通性校验")
    def put(self, request: Request):
        return result.success(PlatformsSourceSerializer.validate(request.data))

