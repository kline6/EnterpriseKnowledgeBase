# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： xpack.py
    @date：2026/12/11
    @desc: 角色、角色成员、插件级配置（登录认证、平台来源）数据结构
"""
import uuid_utils.compat as uuid
from django.db import models

from common.mixins.app_model_mixin import AppModelMixin
from users.models import User


class RoleType(models.TextChoices):
    ADMIN = 'ADMIN', '系统管理员'
    USER = 'USER', '普通用户'
    WORKSPACE_MANAGE = 'WORKSPACE_MANAGE', '工作空间管理员'
    CUSTOM = 'CUSTOM', '自定义角色'


class Role(AppModelMixin):
    """角色"""
    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name='主键id')
    name = models.CharField(max_length=150, verbose_name='角色名称', unique=True, db_index=True)
    desc = models.CharField(max_length=256, verbose_name='角色描述', default='')
    type = models.CharField(max_length=32, verbose_name='角色类型', choices=RoleType.choices,
                            default=RoleType.CUSTOM, db_index=True)
    permissions = models.JSONField(verbose_name='权限列表', default=list)
    # NULL is an immutable legacy policy, including every role predating this migration.
    local_grants = models.JSONField(null=True, editable=False, verbose_name='本地目录只读授权')
    is_builtin = models.BooleanField(verbose_name='是否内置角色', default=False)

    class Meta:
        db_table = 'role'


class RoleUserRelation(models.Model):
    """角色-用户关系"""
    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name='主键id')
    role = models.ForeignKey(Role, on_delete=models.CASCADE, verbose_name='角色')
    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name='用户')
    create_time = models.DateTimeField(verbose_name='创建时间', auto_now_add=True, null=True, db_index=True)

    class Meta:
        db_table = 'role_user_relation'
        unique_together = ('role_id', 'user_id')


class PluginSetting(models.Model):
    """Kline 本地管理配置：登录认证、平台来源等"""
    key = models.CharField(primary_key=True, max_length=128, verbose_name='配置键')
    meta = models.JSONField(verbose_name='配置数据', default=dict)
    update_time = models.DateTimeField(verbose_name='更新时间', auto_now=True, null=True)

    class Meta:
        db_table = 'plugin_setting'
