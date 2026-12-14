"""Kline-local read-only directory roles. Never interpret historical Role.permissions as grants."""
from django.utils.translation import gettext_lazy as _

from common.constants.permission_constants import PermissionConstants
from common.database_model_manage.database_model_manage import DatabaseModelManage
from common.exception.app_exception import AppApiException, AppUnauthorizedFailed
from kline import settings
from system_manage.models.xpack import RoleType, RoleUserRelation
from users.models import User

DIRECTORY_POLICY = 'directory_v1'
DIRECTORY_IDS = frozenset((str(PermissionConstants.ROLE_READ.value), str(PermissionConstants.USER_READ.value)))


def local_directory_enabled():
    """Provider roles and Kline's independent directory must never be combined."""
    return settings.edition == 'KLINE' and all(DatabaseModelManage.get_model(key) is None for key in (
        'workspace_user_role_mapping', 'workspace_model', 'role_model', 'role_permission_mapping_model',
    ))


def require_directory_admin(actor_id):
    if not actor_id or not User.objects.filter(pk=actor_id, role=RoleType.ADMIN, is_active=True).exists():
        raise AppUnauthorizedFailed(403, _('No permission to access'))


def policy_kind(role):
    if (local_directory_enabled() and not role.is_builtin and role.type == RoleType.USER
            and role.local_grants is not None):
        return DIRECTORY_POLICY
    return 'legacy'


def validate_choices(entries):
    if not isinstance(entries, list) or len(entries) > len(DIRECTORY_IDS):
        raise AppApiException(1001, _('请仅配置支持的目录读取权限'))
    seen = set()
    grants = []
    for item in entries:
        if (not isinstance(item, dict) or set(item) != {'id', 'enable'} or type(item['enable']) is not bool
                or not isinstance(item['id'], str) or item['id'] not in DIRECTORY_IDS or item['id'] in seen):
            raise AppApiException(1001, _('请仅配置支持的目录读取权限'))
        seen.add(item['id'])
        if item['enable']:
            grants.append(item['id'])
    return sorted(grants)


def reviewed_ids(values):
    # An unknown or malformed policy contributes no permissions, not a partial result.
    if (not isinstance(values, list) or len(values) > len(DIRECTORY_IDS)
            or not all(isinstance(value, str) and value in DIRECTORY_IDS for value in values)
            or len(values) != len(set(values))):
        return []
    return values


def directory_grants(user):
    if not user.is_active or user.role != RoleType.USER or not local_directory_enabled():
        return []
    # One query per authenticated ordinary request, even with a warm resource cache.
    # Never use workspace membership strings or infer privileges from role names/types.
    policies = RoleUserRelation.objects.filter(
        user_id=user.pk, role__type=RoleType.USER, role__is_builtin=False, role__local_grants__isnull=False,
    ).values_list('role__local_grants', flat=True)
    return sorted({permission for values in policies for permission in reviewed_ids(values)})
