# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file: operate_log.py
    @date：2026/12/11 19:45
    @desc: 操作日志（本地扩展模块）
"""
import io
import json
from datetime import datetime, timedelta

from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from rest_framework.request import Request
from rest_framework.views import APIView

from common import result
from common.auth import TokenAuth
from common.auth.authentication import has_permissions
from common.constants.permission_constants import PermissionConstants, RoleConstants
from system_manage.models.operate_log import OperateLog
from system_manage.models.xpack import PluginSetting
from system_manage.serializers.operate_log import OperateLogSerializer

MENU_OPTIONS = [
    {'menu': 'application', 'menu_label': '智能体'},
    {'menu': 'knowledge', 'menu_label': '知识库'},
    {'menu': 'tool', 'menu_label': '工具'},
    {'menu': 'model', 'menu_label': '模型'},
    {'menu': 'user', 'menu_label': '用户管理'},
    {'menu': 'role', 'menu_label': '角色管理'},
    {'menu': 'workspace', 'menu_label': '工作空间'},
    {'menu': 'chat_user', 'menu_label': '对话用户'},
    {'menu': 'group', 'menu_label': '用户组'},
    {'menu': 'authentication', 'menu_label': '登录认证'},
    {'menu': 'login', 'menu_label': '登录'},
    {'menu': 'other', 'menu_label': '其他'},
]

CLEAN_TIME_KEY = 'operate_log_clean_time'


def _parse_time(value):
    if not value:
        return None
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
        try:
            return timezone.make_aware(datetime.strptime(value, fmt))
        except ValueError:
            continue
    return None


def _filtered_queryset(request: Request):
    queryset = OperateLog.objects.order_by('-operate_time', '-id')
    start_time = _parse_time(request.query_params.get('start_time'))
    end_value = request.query_params.get('end_time')
    end_time = _parse_time(end_value)
    if start_time:
        queryset = queryset.filter(operate_time__gte=start_time)
    if end_time:
        if len(end_value) == 10 and end_time.date() < datetime.max.date():
            # Date-picker values include the whole final day in the active time zone.
            queryset = queryset.filter(operate_time__lt=end_time + timedelta(days=1))
        else:
            queryset = queryset.filter(operate_time__lte=end_time)
    user = request.query_params.get('user')
    if user:
        queryset = queryset.filter(Q(user_name__icontains=user) | Q(user_id__icontains=user))
    status_value = request.query_params.get('status')
    if status_value in ('200', '500'):
        success = Q(status__regex=r'^2[0-9]{2}$')
        queryset = queryset.filter(success if status_value == '200' else ~success)
    elif status_value:
        queryset = queryset.filter(status=status_value)
    ip_address = request.query_params.get('ip_address')
    if ip_address:
        queryset = queryset.filter(ip_address__icontains=ip_address)
    menu = request.query_params.get('menu')
    if menu:
        try:
            menu_list = json.loads(menu)
        except (TypeError, ValueError):
            menu_list = [menu]
        if isinstance(menu_list, list) and menu_list:
            queryset = queryset.filter(menu__in=menu_list)
    workspace_ids = request.query_params.get('workspace_ids')
    if workspace_ids:
        try:
            workspace_list = json.loads(workspace_ids)
        except (TypeError, ValueError):
            workspace_list = [workspace_ids]
        if isinstance(workspace_list, list) and workspace_list:
            queryset = queryset.filter(workspace_id__in=workspace_list)
    return queryset


class OperateLogView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(description='操作日志分页', methods=['GET'])
    @has_permissions(RoleConstants.ADMIN, PermissionConstants.OPERATION_LOG_READ)
    def get(self, request: Request, current_page: int, page_size: int):
        if current_page < 1 or not 1 <= page_size <= 1000:
            return result.error('分页参数无效')
        queryset = _filtered_queryset(request)
        total = queryset.count()
        start = (current_page - 1) * page_size
        records = queryset[start:start + page_size]
        return result.success({
            'total': total,
            'records': OperateLogSerializer(records, many=True).data,
            'current': current_page,
            'size': page_size,
        })


class OperateLogMenuView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(description='操作日志模块选项', methods=['GET'])
    @has_permissions(RoleConstants.ADMIN, PermissionConstants.OPERATION_LOG_READ)
    def get(self, request: Request):
        used = OperateLog.objects.order_by('menu', 'menu_label').values_list('menu', 'menu_label').distinct()
        options = []
        seen = set()
        for menu, menu_label in used:
            if not menu or menu in seen:
                continue
            seen.add(menu)
            options.append({'menu': menu, 'menu_label': menu_label or menu})
        for item in MENU_OPTIONS:
            if item['menu'] not in seen:
                options.append(item)
        return result.success(options)


class OperateLogCleanTimeView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(description='读取清理周期', methods=['GET'])
    @has_permissions(RoleConstants.ADMIN, PermissionConstants.OPERATION_LOG_READ,
                     PermissionConstants.OPERATION_LOG_CLEAR_POLICY)
    def get(self, request: Request):
        setting = PluginSetting.objects.filter(key=CLEAN_TIME_KEY).first()
        value = 180
        if setting and isinstance(setting.meta, dict):
            value = setting.meta.get('clean_time', 180)
        return result.success(value)

    @extend_schema(description='保存清理周期', methods=['POST'])
    @has_permissions(RoleConstants.ADMIN, PermissionConstants.OPERATION_LOG_CLEAR_POLICY)
    def post(self, request: Request):
        clean_time = request.data.get('clean_time') if isinstance(request.data, dict) else None
        if type(clean_time) is not int or not 1 <= clean_time <= 100000:
            return result.error('日志保留天数应为 1 至 100000 之间的整数')
        PluginSetting.objects.update_or_create(
            key=CLEAN_TIME_KEY,
            defaults={'meta': {'clean_time': clean_time}},
        )
        return result.success(True)


class OperateLogExportView(APIView):
    authentication_classes = [TokenAuth]

    @extend_schema(description='导出操作日志', methods=['POST'])
    @has_permissions(RoleConstants.ADMIN, PermissionConstants.OPERATION_LOG_EXPORT)
    def post(self, request: Request):
        queryset = _filtered_queryset(request).defer('details')[:5000]
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet('操作日志')
        sheet.append(['模块', '操作', '对象', '用户', '工作空间', '状态', 'IP', '操作时间'])
        for item in queryset.iterator(chunk_size=500):
            operation_object = item.operation_object if isinstance(item.operation_object, dict) else {}
            values = [
                item.menu_label or item.menu,
                item.operate,
                operation_object.get('name', ''),
                item.user_name,
                item.workspace_name,
                item.status,
                item.ip_address,
                timezone.localtime(item.operate_time).strftime('%Y-%m-%d %H:%M:%S') if item.operate_time else '',
            ]
            # Preserve user-provided display names as literal spreadsheet text.
            cells = [WriteOnlyCell(sheet, value=str(value)) for value in values]
            for cell in cells:
                cell.data_type = 's'
            sheet.append(cells)
        buffer = io.BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = 'attachment; filename="log.xlsx"'
        return response
