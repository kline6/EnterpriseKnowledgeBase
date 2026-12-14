"""Kline product identity and capability declarations.

Capabilities describe local implementations, not the caller's permissions. They
never authorize vendor extensions and are not configurable via edition labels.
"""
import logging

PRODUCT = 'Kline'
EDITION = 'KLINE'
BASELINE_EDITION = 'CE'
CAPABILITIES = (
    'appearance_settings',
    'authentication_settings',
    'chat_user_management',
    'operation_log',
    'resource_management',
    'role_management',
    'shared_resources',
    'workspace',
)


def vendor_license_is_valid():
    """Only a successful explicit result from a registered validator counts."""
    from common.database_model_manage.database_model_manage import DatabaseModelManage

    try:
        validator = DatabaseModelManage.get_model('license_is_valid')
        return callable(validator) and validator() is True
    except Exception:
        # Never include provider data, credentials or exception contents in logs.
        logging.getLogger(__name__).warning('Vendor license verification unavailable')
        return False
