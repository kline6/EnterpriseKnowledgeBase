from django.urls import path

from . import views

app_name = "system_manage"
# @formatter:off
# fmt: off
urlpatterns = [
    # 资源管理-模型分页列表（其余模型接口由别名中间件转发到默认工作区）
    path('system/resource/model/<int:current_page>/<int:page_size>', views.SystemResourceModelView.as_view()),
    # Kline 工作空间管理（单工作区）
    path('workspace/by_user', views.WorkspaceByUserView.as_view()),
    path('workspace/current_user', views.WorkspaceCurrentUserView.as_view()),
    path('workspace', views.SystemWorkspaceView.as_view()),
    path('workspace/<str:workspace_id>/check', views.SystemWorkspaceCheckView.as_view()),
    path('workspace/<str:workspace_id>/user_list/<int:current_page>/<int:page_size>',
         views.SystemWorkspaceMemberView.as_view()),
    path('workspace/<str:workspace_id>/add_member', views.SystemWorkspaceMemberOperateView.as_view()),
    path('workspace/<str:workspace_id>/remove_member/<str:user_relation_id>',
         views.SystemWorkspaceMemberOperateView.as_view()),
    path('workspace/<str:workspace_id>', views.SystemWorkspaceDeleteView.as_view()),
    path('workspace/<str:workspace_id>/user_resource_permission/user/<str:user_id>/resource/<str:resource>', views.WorkSpaceUserResourcePermissionView.as_view()),
    path('workspace/<str:workspace_id>/user_resource_permission/user/<str:user_id>/resource/<str:resource>/<int:current_page>/<int:page_size>', views.WorkSpaceUserResourcePermissionView.Page.as_view()),
    path('workspace/<str:workspace_id>/resource_user_permission/resource/<str:target>/resource/<str:resource>', views.WorkspaceResourceUserPermissionView.as_view()),
    path('workspace/<str:workspace_id>/resource_user_permission/resource/<str:target>/resource/<str:resource>/<int:current_page>/<int:page_size>', views.WorkspaceResourceUserPermissionView.Page.as_view()),
    path('workspace/<str:workspace_id>/resource_mapping/<str:resource>/<str:resource_id>/<int:current_page>/<int:page_size>', views.ResourceMappingView.as_view()),
    path('workspace/<str:workspace_id>/mapping_resource/<str:resource>/<str:resource_id>/<int:current_page>/<int:page_size>', views.MappingResourceView.as_view()),
    path('email_setting', views.SystemSetting.Email.as_view()),
    path('profile', views.SystemProfile.as_view()),
    path('display/info', views.DisplayView.as_view()),
    path('display/update', views.DisplayUpdateView.as_view()),
    path('valid/<str:valid_type>/<int:valid_count>', views.Valid.as_view()),
    # Kline 本地管理模块
    path('role_list/current_user', views.RoleListCurrentUserView.as_view()),
    path('user_manage/batch/add_role', views.BatchRoleView.as_view()),
    path('user_manage/batch/add_role_ee', views.BatchRoleView.as_view()),
    path('system/role', views.RoleView.as_view()),
    path('system/role/<str:role_id>', views.RoleOperateView.as_view()),
    path('system/role/template/<str:role_type>', views.RoleTemplateView.as_view()),
    path('system/role/<str:role_id>/permission', views.RolePermissionView.as_view()),
    path('system/role/<str:role_id>/user_list/<int:current_page>/<int:page_size>', views.RoleMemberPageView.as_view()),
    path('system/role/<str:role_id>/add_member', views.RoleAddMemberView.as_view()),
    path('system/role/<str:role_id>/remove_member/<str:user_relation_id>', views.RoleRemoveMemberView.as_view()),
    path('system/chat_user/list', views.ChatUserListView.as_view()),
    path('system/chat_user/user_manage/<int:current_page>/<int:page_size>', views.ChatUserManagePageView.as_view()),
    path('system/chat_user', views.ChatUserView.as_view()),
    path('system/chat_user/batch_add_group', views.ChatUserBatchAddGroupView.as_view()),
    path('system/chat_user/batch_delete', views.ChatUserBatchDeleteView.as_view()),
    path('system/chat_user/sync_types', views.ChatUserSyncTypesView.as_view()),
    path('system/chat_user/sync/<str:sync_type>', views.ChatUserSyncView.as_view()),
    path('system/chat_user/<str:user_id>', views.ChatUserOperateView.as_view()),
    path('system/chat_user/<str:user_id>/re_password', views.ChatUserPasswordView.as_view()),
    path('system/group', views.UserGroupView.as_view()),
    path('system/group/<str:user_group_id>', views.UserGroupOperateView.as_view()),
    path('system/group/<str:user_group_id>/add_member', views.UserGroupAddMemberView.as_view()),
    path('system/group/<str:user_group_id>/remove_member', views.UserGroupRemoveMemberView.as_view()),
    path('system/group/<str:user_group_id>/user_list/<int:current_page>/<int:page_size>', views.UserGroupMemberPageView.as_view()),
    path('auth/setting', views.AuthSettingView.as_view()),
    path('auth/connection', views.AuthConnectionView.as_view()),
    path('auth/<str:auth_type>/detail', views.AuthDetailView.as_view()),
    path('auth/<str:auth_type>/info', views.AuthInfoView.as_view()),
    path('login/auth/<str:auth_type>/detail', views.LoginAuthDetailView.as_view()),
    path('platform/source', views.PlatformSourceView.as_view()),
    # 对话用户登录认证（前端 chat-user 模块实际前缀）
    path('chat_user/auth/types', views.AuthTypesView.as_view()),
    path('chat_user/auth/connection', views.AuthConnectionView.as_view(chat=True)),
    path('chat_user/auth/platform/source', views.PlatformSourceView.as_view(chat=True)),
    path('chat_user/auth/<str:auth_type>/detail', views.AuthDetailView.as_view(chat=True)),
    path('chat_user/auth/<str:auth_type>/info', views.AuthInfoView.as_view(chat=True)),
    # 操作日志
    path('operate_log/<int:current_page>/<int:page_size>', views.OperateLogView.as_view()),
    path('operate_log/menu_operation_option/', views.OperateLogMenuView.as_view()),
    path('operate_log/get_clean_time', views.OperateLogCleanTimeView.as_view()),
    path('operate_log/save', views.OperateLogCleanTimeView.as_view()),
    path('operate_log/export/', views.OperateLogExportView.as_view())
]
