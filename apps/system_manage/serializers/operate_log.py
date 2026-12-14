# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file: operate_log.py
    @date：2026/12/11 19:45
    @desc: 操作日志序列化
"""
from django.utils import timezone
from rest_framework import serializers

from system_manage.models.operate_log import OperateLog


class OperateLogSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    create_time = serializers.DateTimeField(source='operate_time', read_only=True)
    operate_time = serializers.SerializerMethodField()

    class Meta:
        model = OperateLog
        fields = ['id', 'menu', 'menu_label', 'operate', 'operation_object', 'user', 'user_id',
                  'workspace_id', 'workspace_name', 'status', 'ip_address', 'details', 'operate_time', 'create_time']

    def get_user(self, obj):
        return {'id': obj.user_id, 'username': obj.user_name}

    def get_status(self, obj):
        try:
            return int(obj.status)
        except (TypeError, ValueError):
            return 500

    def get_operate_time(self, obj):
        return timezone.localtime(obj.operate_time).strftime('%Y-%m-%d %H:%M:%S') if obj.operate_time else ''
