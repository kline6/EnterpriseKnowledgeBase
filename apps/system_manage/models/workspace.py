# coding=utf-8
"""
@project: kline
@Author：kline
@file： workspace.py
@date：2026/12/11 19:56
@desc: 工作空间与成员关系模型，支撑系统设置-工作空间的新建、重命名、删除与成员管理。
"""
import uuid_utils.compat as uuid

from django.db import models


class Workspace(models.Model):
    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    name = models.CharField(max_length=64, unique=True, verbose_name="工作空间名称", db_index=True)
    create_time = models.DateTimeField(verbose_name="创建时间", auto_now_add=True, null=True, db_index=True)
    update_time = models.DateTimeField(verbose_name="修改时间", auto_now=True, null=True, db_index=True)

    class Meta:
        db_table = "workspace"

    def to_dict(self, user_count: int = 0):
        return {
            'id': str(self.id),
            'name': self.name,
            'user_count': user_count,
        }


class WorkspaceUserRelation(models.Model):
    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, verbose_name="工作空间")
    user = models.ForeignKey('users.User', on_delete=models.CASCADE, verbose_name="用户")
    role = models.CharField(max_length=150, verbose_name="角色", default="USER")
    create_time = models.DateTimeField(verbose_name="创建时间", auto_now_add=True, null=True, db_index=True)

    class Meta:
        db_table = "workspace_user_relation"
        constraints = [
            models.UniqueConstraint(fields=('workspace', 'user', 'role'), name='workspace_member_role_uniq'),
        ]

    def to_dict(self, workspace_id: str, user):
        return {
            'user_relation_id': str(self.id),
            'user_id': str(user.id),
            'username': user.username,
            'nick_name': user.nick_name,
            'role_id': self.role or 'USER',
            'role_name': self.role or 'USER',
        }
