# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： system.py
    @date：2025/6/4 16:01
    @desc:
"""
import os

from rest_framework import serializers

from common.edition import BASELINE_EDITION, CAPABILITIES, EDITION, PRODUCT, vendor_license_is_valid
from common.utils.rsa_util import get_key_pair_by_sql


class SystemProfileResponseSerializer(serializers.Serializer):
    version = serializers.CharField(required=True, label="version")
    product = serializers.CharField()
    baseline_edition = serializers.CharField()
    capabilities = serializers.ListField(child=serializers.CharField())
    rsa = serializers.CharField()
    edition = serializers.CharField(required=True, label="edition")
    license_is_valid = serializers.BooleanField(required=True, label="License is valid")


class SystemProfileSerializer(serializers.Serializer):
    @staticmethod
    def profile():
        return {
            'version': os.environ.get('KLINE_VERSION') or 'dev',
            'product': PRODUCT,
            'edition': EDITION,
            'baseline_edition': BASELINE_EDITION,
            'capabilities': list(CAPABILITIES),
            'license_is_valid': vendor_license_is_valid(),
            'rsa': get_key_pair_by_sql().get('key'),
        }
