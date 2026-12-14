# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： display.py
    @date：2026/12/11
    @desc: 界面外观（主题、图标、登录页素材、标题、slogan）读写接口
"""
import json
import os

from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.views import APIView

from common import result
from common.auth import TokenAuth
from common.auth.authentication import has_permissions
from common.constants.permission_constants import PermissionConstants, RoleConstants
from common.edition import PRODUCT
from kline.conf import PROJECT_DIR

# 外观配置落盘位置，形如 data/display_setting.json
DISPLAY_SETTING_FILE = os.path.join(PROJECT_DIR, 'data', 'display_setting.json')

DISPLAY_DEFAULT = {
    'theme': '',
    'icon': '',
    'loginLogo': '',
    'loginImage': '',
    'title': PRODUCT,
    'slogan': '',
}


def _read_display_setting() -> dict:
    setting = dict(DISPLAY_DEFAULT)
    if os.path.exists(DISPLAY_SETTING_FILE):
        try:
            with open(DISPLAY_SETTING_FILE, 'r', encoding='utf-8') as f:
                setting.update(json.load(f) or {})
        except (ValueError, OSError):
            pass
    return setting


def _write_display_setting(data: dict) -> None:
    os.makedirs(os.path.dirname(DISPLAY_SETTING_FILE), exist_ok=True)
    tmp = DISPLAY_SETTING_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DISPLAY_SETTING_FILE)


class DisplayView(APIView):
    # The login page only needs the public, read-only route.
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        methods=['GET'],
        description=_('Get display setting'),
        operation_id=_('Get display setting'),  # type: ignore
        tags=[_('System parameters')]  # type: ignore
    )
    def get(self, request: Request):
        setting = _read_display_setting()
        # Normalize only a legacy default in the response. Never rewrite customer settings.
        title = setting.get('title')
        if isinstance(title, str) and title.strip().casefold() == PRODUCT.casefold():
            setting['title'] = PRODUCT
        return result.success(setting)


class DisplayUpdateView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(
        methods=['PUT'],
        description=_('Update display setting'),
        operation_id=_('Update display setting'),  # type: ignore
        tags=[_('System parameters')]  # type: ignore
    )
    @has_permissions(RoleConstants.ADMIN, PermissionConstants.APPEARANCE_SETTINGS_EDIT)
    def put(self, request: Request):
        data = request.data if isinstance(request.data, dict) else {}
        setting = _read_display_setting()
        for key in DISPLAY_DEFAULT:
            if key in data:
                setting[key] = data[key]
        _write_display_setting(setting)
        return result.success(True)
