# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： valid_serializers.py
    @date：2024/7/8 18:00
    @desc: 上游兼容接口：按服务端声明的资源额度执行预检。
"""
from django.apps import apps
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from common.exception.app_exception import AppApiException
from common.utils.common import check_license_quota

# The old UI uses "knowledge"; older API clients may still send "dataset".
LIMITS = {
    'application': ('application.Application', 5),
    'knowledge': ('knowledge.Knowledge', 50),
    'user': ('users.User', 2),
}
LIMITS['dataset'] = LIMITS['knowledge']


class ValidSerializer(serializers.Serializer):
    valid_type = serializers.ChoiceField(choices=tuple(LIMITS), label=_('type'))
    valid_count = serializers.IntegerField(min_value=1, label=_('check quantity'))

    def valid(self, is_valid=True):
        if is_valid and not self.is_valid():
            raise AppApiException(400, _('Invalid resource type or count.'))
        model_name, limit = LIMITS[self.validated_data['valid_type']]
        if self.validated_data['valid_count'] != limit:
            raise AppApiException(400, _('Invalid resource limit.'))
        check_license_quota(apps.get_model(model_name), limit,
                            _('Resource limit reached: {limit}.').format(limit=limit))
        return True
