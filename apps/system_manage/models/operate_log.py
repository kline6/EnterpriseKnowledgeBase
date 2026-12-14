# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file: operate_log.py
    @date：2026/12/11 19:44
    @desc: 操作日志模型（本地扩展模块）
"""
import uuid

from django.db import models


class OperateLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, verbose_name="ID")
    menu = models.CharField(max_length=64, default='', verbose_name="模块标识")
    menu_label = models.CharField(max_length=64, default='', verbose_name="模块名称")
    operate = models.CharField(max_length=128, default='', verbose_name="操作")
    operation_object = models.JSONField(default=dict, verbose_name="操作对象")
    user_id = models.CharField(max_length=64, default='', verbose_name="用户ID")
    user_name = models.CharField(max_length=128, default='', verbose_name="用户名")
    workspace_id = models.CharField(max_length=64, default='default', verbose_name="工作空间ID")
    workspace_name = models.CharField(max_length=64, default='default', verbose_name="工作空间")
    status = models.CharField(max_length=8, default='200', verbose_name="状态")
    ip_address = models.CharField(max_length=64, default='', verbose_name="IP")
    details = models.JSONField(default=dict, verbose_name="详情")
    operate_time = models.DateTimeField(auto_now_add=True, verbose_name="操作时间")

    class Meta:
        db_table = "operate_log"
        ordering = ['-operate_time']
        indexes = [
            models.Index(fields=['-operate_time', '-id'], name='operate_log_time_id_idx'),
        ]
