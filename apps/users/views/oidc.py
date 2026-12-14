"""OIDC browser endpoints for Kline's management console only."""
import logging
from urllib.parse import urlsplit

from django.http import HttpResponseRedirect
from django.utils.translation import gettext_lazy as _
from rest_framework.parsers import JSONParser
from rest_framework.views import APIView

from common import result
from kline.const import CONFIG
from users.serializers import oidc
from users.serializers.login import LoginSerializer
from users.views.login import login_response

_BROWSER = 'kline_oidc_browser'
logger = logging.getLogger(__name__)


def _cookie_path(request):
    prefix = request.META.get('SCRIPT_NAME', '').rstrip('/') + CONFIG.get_admin_path().rstrip('/')
    return prefix + '/api/login/oidc/'


def _config(request):
    config = oidc.provider()
    if config is None:
        raise oidc.SignInDenied()
    redirect = urlsplit(config['redirect_uri'])
    if redirect.scheme != request.scheme:
        raise oidc.SignInDenied()
    if request.method == 'POST':
        origin = request.headers.get('Origin')
        if origin and origin != f'{redirect.scheme}://{redirect.netloc}':
            raise oidc.SignInDenied()
    return config


def _private(response):
    response['Cache-Control'] = 'no-store'
    response['Referrer-Policy'] = 'no-referrer'
    return response


def _denied():
    return result.Result(403, _('Single sign-on is not available for this account.'), response_status=403)


class OIDCStartView(APIView):
    authentication_classes = []

    def get(self, request):
        try:
            target, browser = oidc.begin(_config(request))
            response = HttpResponseRedirect(target)
            response.set_cookie(_BROWSER, browser, max_age=oidc.LIFETIME, path=_cookie_path(request),
                                httponly=True, secure=request.is_secure(), samesite='Lax')
        except oidc.SignInDenied:
            response = _denied()
        except Exception as exc:
            logger.warning('OIDC sign-in could not start (%s)', type(exc).__name__)
            response = _denied()
        return _private(response)


class OIDCCallbackView(APIView):
    authentication_classes = []
    parser_classes = [JSONParser]

    def post(self, request):
        try:
            user = oidc.complete(_config(request), request.data, request.COOKIES.get(_BROWSER))
            attempts = LoginSerializer.get_auth_setting().get('failed_attempts', 5)
            if LoginSerializer._is_account_locked(user.username, attempts):
                raise oidc.SignInDenied()
            response = login_response(request, LoginSerializer.issue_session(user))
            request.user = user  # Let the normal audit middleware capture the authenticated actor.
        except oidc.SignInDenied:
            response = _denied()
        except Exception as exc:
            # Do not log request bodies, authorization codes, identity tokens or attributes.
            logger.warning('OIDC sign-in unavailable (%s)', type(exc).__name__)
            response = _denied()
        response.delete_cookie(_BROWSER, path=_cookie_path(request), samesite='Lax')
        return _private(response)
