"""Kline administrator sign-in: OIDC authorization code + PKCE, one pinned issuer.

The deployment supplies one public OIDC client and a subject -> existing OIDC user
UUID mapping. Neither the login form nor a provider claim can provision accounts,
link a local account by email, enable a user, or assign roles.
"""
import base64
import hashlib
import json
import secrets
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import jwt
import requests
from django.conf import settings
from django.core.cache import cache

from common.database_model_manage.database_model_manage import DatabaseModelManage
from kline.const import CONFIG
from users.models import User

LIFETIME = 300
_REQUIRED = ('issuer', 'authorization_endpoint', 'token_endpoint', 'jwks_uri', 'client_id', 'redirect_uri')


class SignInDenied(Exception):
    """Deliberately omit identity, code and provider response details."""


def _origin(url):
    parsed = urlsplit(url)
    if (not parsed.hostname or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or '\\' in url or any(c.isspace() for c in url)):
        raise ValueError()
    if parsed.scheme != 'https':
        # Only the in-process, memory-database test harness can opt into HTTP.
        db = settings.DATABASES['default']
        if not (parsed.scheme == 'http' and parsed.hostname == '127.0.0.1'
                and getattr(settings, 'KLINE_OIDC_TEST_LOOPBACK', False) is True
                and db['ENGINE'] == 'django.db.backends.sqlite3'
                and (db['NAME'] == ':memory:' or 'mode=memory' in str(db['NAME']))):
            raise ValueError()
    return parsed.scheme, parsed.hostname, parsed.port


def provider():
    """Read YAML OIDC or KLINE_OIDC JSON. Incomplete configuration never enables SSO."""
    try:
        config = CONFIG.get('OIDC')
        if isinstance(config, str):
            config = json.loads(config)
        if not isinstance(config, dict) or config.get('enabled') is not True:
            return None
        if DatabaseModelManage.get_model('auth_setting') is not None:
            return None
        if any(not isinstance(config.get(k), str) or not config[k].strip() for k in _REQUIRED):
            return None
        issuer = _origin(config['issuer'])
        if any(_origin(config[k]) != issuer for k in ('authorization_endpoint', 'token_endpoint', 'jwks_uri')):
            return None
        _origin(config['redirect_uri'])
        if not urlsplit(config['redirect_uri']).path.endswith(CONFIG.get_admin_path().rstrip('/') + '/login/oidc/callback'):
            return None
        bindings = config.get('bindings')
        if not isinstance(bindings, dict) or not bindings:
            return None
        if any(not isinstance(sub, str) or not sub or len(sub) > 255 or not isinstance(uid, str)
               for sub, uid in bindings.items()):
            return None
        if len({UUID(uid) for uid in bindings.values()}) != len(bindings):
            return None
        return config
    except (ValueError, TypeError, KeyError):
        return None


def _digest(value):
    return hashlib.sha256(value.encode('ascii')).digest()


def _transaction_key(config, state, browser):
    # Bind discovery metadata and the browser independently of the IdP's state value.
    values = [config[key] for key in _REQUIRED] + [state, browser]
    return 'kline:oidc:' + _digest(json.dumps(values)).hex()


def begin(config):
    browser, state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(4))
    key = _transaction_key(config, state, browser)
    if not cache.add(key, {'nonce': nonce, 'verifier': verifier}, timeout=LIFETIME):
        raise SignInDenied()
    query = urlencode({
        'client_id': config['client_id'], 'redirect_uri': config['redirect_uri'],
        'scope': 'openid', 'response_type': 'code', 'state': state, 'nonce': nonce,
        'code_challenge': base64.urlsafe_b64encode(_digest(verifier)).rstrip(b'=').decode('ascii'),
        'code_challenge_method': 'S256',
    })
    return config['authorization_endpoint'] + '?' + query, browser


def _read_json(session, method, endpoint, **kwargs):
    with session.request(method, endpoint, timeout=(3, 5), allow_redirects=False, stream=True,
                         headers={'Accept': 'application/json'}, **kwargs) as response:
        if response.status_code != 200:
            raise SignInDenied()
        body = bytearray()
        for part in response.iter_content(chunk_size=16384):
            body.extend(part)
            if len(body) > 256 * 1024:
                raise SignInDenied()
        payload = json.loads(body)
        if not isinstance(payload, dict) or 'error' in payload:
            raise SignInDenied()
        return payload


def _subject(config, code, transaction):
    with requests.Session() as session:
        session.trust_env = False
        tokens = _read_json(session, 'POST', config['token_endpoint'], data={
            'grant_type': 'authorization_code', 'code': code, 'client_id': config['client_id'],
            'redirect_uri': config['redirect_uri'], 'code_verifier': transaction['verifier'],
        })
        if (not isinstance(tokens.get('access_token'), str) or not tokens['access_token']
                or str(tokens.get('token_type', '')).lower() != 'bearer'):
            raise SignInDenied()
        token = tokens['id_token']
        header = jwt.get_unverified_header(token)
        kid = header.get('kid')
        if header.get('alg') != 'RS256' or not isinstance(kid, str) or not kid:
            raise SignInDenied()
        keys = _read_json(session, 'GET', config['jwks_uri'])['keys']
    matches = [key for key in keys if isinstance(key, dict) and key.get('kid') == kid]
    if len(matches) != 1:
        raise SignInDenied()
    key = matches[0]
    if (key.get('kty') != 'RSA' or key.get('use', 'sig') != 'sig' or key.get('alg', 'RS256') != 'RS256'
            or 'verify' not in key.get('key_ops', ['verify'])):
        raise SignInDenied()
    public = jwt.PyJWK.from_dict(key, algorithm='RS256').key
    if public.key_size < 2048:
        raise SignInDenied()
    claims = jwt.decode(token, public, algorithms=['RS256'], issuer=config['issuer'], audience=config['client_id'],
                        options={'require': ['iss', 'sub', 'aud', 'iat', 'exp', 'nonce'], 'strict_aud': True})
    if (claims.get('azp', config['client_id']) != config['client_id']
            or not secrets.compare_digest(claims['nonce'], transaction['nonce'])):
        raise SignInDenied()
    return claims['sub']


def complete(config, data, browser):
    if not isinstance(data, dict) or not isinstance(browser, str) or len(browser) != 43:
        raise SignInDenied()
    state = data.get('state')
    if not isinstance(state, str) or len(state) != 43:
        raise SignInDenied()
    key = _transaction_key(config, state, browser)
    transaction = cache.get(key)
    # Only the request whose atomic delete succeeds may exchange the code.
    if not transaction or not cache.delete(key):
        raise SignInDenied()
    code = data.get('code')
    if ('error' in data or not isinstance(code, str) or not 0 < len(code) <= 4096
            or data.get('iss', config['issuer']) != config['issuer']):
        raise SignInDenied()
    try:
        subject = _subject(config, code, transaction)
    except (jwt.PyJWTError, requests.RequestException, ValueError, TypeError, KeyError, OverflowError):
        raise SignInDenied() from None
    user_id = config['bindings'].get(subject)
    if not user_id:
        raise SignInDenied()
    user = User.objects.filter(pk=user_id, source='OIDC', is_active=True).first()
    if user is None:
        raise SignInDenied()
    return user
