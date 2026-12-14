# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： application_access_token.py
    @date：2025/6/9 17:49
    @desc:
"""
import hashlib

import uuid_utils.compat as uuid
from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from application.models import ApplicationAccessToken, Application
from common.database_model_manage.database_model_manage import DatabaseModelManage
from common.edition import vendor_license_is_valid
from common.exception.app_exception import AppApiException


def chat_authentication_available():
    """The community fork has no standalone application login provider."""
    return (DatabaseModelManage.get_model('application_setting') is not None
            and DatabaseModelManage.get_model('chat_platform') is not None
            and vendor_license_is_valid())


class AccessTokenEditSerializer(serializers.Serializer):
    access_token_reset = serializers.BooleanField(required=False,
                                                  label=_("Reset Token"))
    is_active = serializers.BooleanField(required=False, label=_("Is it enabled"))
    access_num = serializers.IntegerField(required=False, max_value=10000000,
                                          min_value=0,
                                          label=_("Number of visits"))
    white_active = serializers.BooleanField(required=False,
                                            label=_("Whether to enable whitelist"))
    white_list = serializers.ListSerializer(required=False, child=serializers.CharField(required=True,
                                                                                        label=_("Whitelist")),
                                            label=_("Whitelist"))
    show_source = serializers.BooleanField(required=False,
                                           label=_("Whether to display knowledge sources"))
    show_exec = serializers.BooleanField(required=False,
                                         label=_("Display execution details"))
    language = serializers.CharField(required=False, allow_blank=True, allow_null=True,
                                     label=_("language"))
    authentication = serializers.BooleanField(default=False, label="Do you need authentication")

    authentication_value = serializers.JSONField(required=False, label="Certified value", default=dict)


class AccessTokenSerializer(serializers.Serializer):
    application_id = serializers.UUIDField(required=True, label=_("Application ID"))
    workspace_id = serializers.CharField(required=False, allow_null=True, allow_blank=True, label=_("Workspace ID"))

    def is_valid(self, *, raise_exception=False):
        super().is_valid(raise_exception=True)
        workspace_id = self.data.get('workspace_id')
        query_set = QuerySet(Application).filter(id=self.data.get('application_id'))
        if workspace_id:
            query_set = query_set.filter(workspace_id=workspace_id)
        if not query_set.exists():
            raise AppApiException(500, _('Application id does not exist'))

    def edit(self, instance):
        self.is_valid(raise_exception=True)
        edit = AccessTokenEditSerializer(data=instance, partial=True)
        edit.is_valid(raise_exception=True)
        changes = dict(edit.validated_data)
        auth_fields = {'authentication', 'authentication_value'}
        if auth_fields.intersection(changes):
            if not chat_authentication_available():
                raise AppApiException(403, _('Application authentication provider unavailable.'))
            if not auth_fields.issubset(changes) or not isinstance(changes['authentication_value'], dict):
                raise AppApiException(400, _('Invalid application authentication settings.'))
        application_access_token = QuerySet(ApplicationAccessToken).get(
            application_id=self.data.get('application_id'))
        if changes.pop('access_token_reset', False):
            changes['access_token'] = hashlib.md5(str(uuid.uuid7()).encode()).hexdigest()[8:24]
        # An unrelated update must never reset a language or existing login requirement.
        for name, value in changes.items():
            setattr(application_access_token, name, value)
        if changes:
            application_access_token.save(update_fields=[*changes, 'update_time'])
        return self.one(with_valid=False)

    def one(self, with_valid=True):
        if with_valid:
            self.is_valid(raise_exception=True)
        application_id = self.data.get("application_id")
        application_access_token = QuerySet(ApplicationAccessToken).filter(
            application_id=application_id).first()
        if application_access_token is None:
            application_access_token = ApplicationAccessToken(application_id=application_id,
                                                              access_token=hashlib.md5(
                                                                  str(uuid.uuid7()).encode()).hexdigest()[
                                                                           8:24], is_active=True)
            application_access_token.save()
        other = {}
        if chat_authentication_available():
            other = {'authentication': application_access_token.authentication,
                     'authentication_value': application_access_token.authentication_value}

        return {'application_id': application_access_token.application_id,
                'access_token': application_access_token.access_token,
                "is_active": application_access_token.is_active,
                'access_num': application_access_token.access_num,
                'white_active': application_access_token.white_active,
                'white_list': application_access_token.white_list,
                'show_source': application_access_token.show_source,
                'show_exec': application_access_token.show_exec,
                'language': application_access_token.language,
                **other,
                }
