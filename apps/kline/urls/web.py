"""
URL configuration for kline project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
import re
from pathlib import Path

from django.http import Http404, HttpResponse, HttpResponseNotFound, HttpResponseRedirect
from django.urls import path, re_path, include
from django.utils._os import safe_join
from django.utils.html import escape, escapejs
from django.views import static
from rest_framework import status

from chat.urls import urlpatterns as chat_urlpatterns
from common.init.init_doc import init_doc
from common.result import Result
from kline import settings
from kline.const import CONFIG

admin_ui_prefix = CONFIG.get_admin_path().rstrip('/')
chat_ui_prefix = CONFIG.get_chat_path().rstrip('/')
admin_api_prefix = admin_ui_prefix[1:] + '/api/'
chat_api_prefix = chat_ui_prefix[1:] + '/api/'
urlpatterns = [
    path(admin_api_prefix, include("users.urls")),
    path(admin_api_prefix, include("tools.urls")),
    path(admin_api_prefix, include("models_provider.urls")),
    path(admin_api_prefix, include("folders.urls")),
    path(admin_api_prefix, include("knowledge.urls")),
    path(admin_api_prefix, include("system_manage.urls")),
    path(admin_api_prefix, include("application.urls")),
    path(admin_api_prefix, include("trigger.urls")),
    path(admin_api_prefix, include("oss.urls", namespace="admin_oss")),
    path(admin_api_prefix, include("homepage.urls")),
    path(chat_api_prefix, include("oss.urls", namespace="chat_oss")),
    path(chat_api_prefix, include("chat.urls")),
    path(f'{admin_ui_prefix[1:]}/', include('oss.retrieval_urls', namespace='admin_oss_retrieval')),
    path(f'{chat_ui_prefix[1:]}/', include('oss.retrieval_urls', namespace='chat_oss_retrieval')),
]
init_doc(urlpatterns, chat_urlpatterns)

ASSET_SUFFIXES = frozenset({
    '.css', '.eot', '.gif', '.html', '.ico', '.jpeg', '.jpg', '.js', '.json', '.map', '.md',
    '.mjs', '.otf', '.png', '.svg', '.ttf', '.wasm', '.webmanifest', '.webp', '.woff', '.woff2',
})


def _ui_mounts():
    # Match a nested chat mount before a shorter admin mount, or vice versa.
    return sorted(((admin_ui_prefix, 'admin'), (chat_ui_prefix, 'chat')), key=lambda item: -len(item[0]))


def _public_path(request, prefix):
    return request.META.get('SCRIPT_NAME', '').rstrip('/') + prefix


def _index_response(request, prefix, app):
    try:
        content = (Path(settings.STATIC_ROOT) / app / 'index.html').read_text(encoding='utf-8')
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return HttpResponseNotFound()

    public = _public_path(request, prefix)
    content = content.replace(f"prefix: '/{app}'", f"prefix: '{escapejs(public)}'")
    if app == 'admin':
        chat = _public_path(request, chat_ui_prefix)
        content = content.replace("chatPrefix: '/chat'", f"chatPrefix: '{escapejs(chat)}'")
    # Vite emits absolute links, while the icon is relative to the current history URL.
    content = content.replace(f'"/{app}/assets/', f'"{escape(public)}/assets/')
    content = content.replace('"./favicon.ico"', f'"{escape(public)}/favicon.ico"')
    headers = {'Cache-Control': 'no-cache'}
    if app == 'admin' and request.path_info.rstrip('/') == prefix + '/login/oidc/callback':
        # Apply before loading any SPA asset, not just after Vue clears the query.
        headers = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'}
    return HttpResponse(content, headers=headers)


def _asset_redirect(request, prefix, app, relative):
    """Resolve old Vite URLs without scanning every static file on every page miss."""
    root = Path(settings.STATIC_ROOT) / app
    target = _public_path(request, prefix) + '/' + relative
    if target == request.path or not Path(safe_join(root, relative)).is_file():
        return HttpResponseNotFound()
    query = request.META.get('QUERY_STRING')
    return HttpResponseRedirect(target + ('?' + query if query else ''))


def page_not_found(request, exception=None):
    route = request.path_info
    if route == '/' and request.method in ('GET', 'HEAD'):
        return HttpResponseRedirect(_public_path(request, admin_ui_prefix) + '/')
    for prefix, app in _ui_mounts():
        if route != prefix and not route.startswith(prefix + '/'):
            continue
        relative = route[len(prefix):].lstrip('/')
        segment = relative.partition('/')[0]
        if segment == 'api':
            return Result(response_status=status.HTTP_404_NOT_FOUND, code=404, message="HTTP_404_NOT_FOUND")
        if request.method not in ('GET', 'HEAD') or segment in ('api-doc', 'oss'):
            return HttpResponseNotFound()
        if relative != 'index.html' and (segment == 'assets' or Path(relative).suffix.lower() in ASSET_SUFFIXES):
            # Older relative bundles can ask for /system/.../assets/foo.js or /system/favicon.ico.
            for directory in ('assets', 'theme', 'tool'):
                marker = f'/{directory}/'
                if marker in relative:
                    return _asset_redirect(request, prefix, app, directory + '/' + relative.rsplit(marker, 1)[1])
            if '/' in relative and segment not in ('assets', 'theme'):
                return _asset_redirect(request, prefix, app, relative.rsplit('/', 1)[1])
            return HttpResponseNotFound()
        return _index_response(request, prefix, app)

    # Prebuilt chunks may still refer to /admin/assets or /chat/assets after a prefix change.
    for prefix, app in _ui_mounts():
        if route.startswith(f'/{app}/assets/') and request.method in ('GET', 'HEAD'):
            return _asset_redirect(request, prefix, app, route[len(app) + 2:])
    return HttpResponseNotFound()


def _serve_ui(request, app, path=''):
    if (request.method in ('GET', 'HEAD') and path and path != 'index.html'
            and path.partition('/')[0] not in ('api', 'api-doc', 'oss')):
        try:
            return static.serve(request, path, document_root=Path(settings.STATIC_ROOT) / app)
        except (Http404, FileNotFoundError):
            pass
    return page_not_found(request)


def _ui_patterns():
    patterns = [path('', page_not_found)]
    for prefix, app in _ui_mounts():
        base = re.escape(prefix.lstrip('/'))
        if not settings.DEBUG:
            patterns.append(re_path(
                rf'^{base}/api-doc/(?P<path>.*)$', static.serve,
                {'document_root': Path(settings.STATIC_ROOT) / 'drf_spectacular_sidecar'},
                name='doc' if app == 'admin' else 'doc_chat',
            ))
        patterns.append(re_path(rf'^{base}(?:/(?P<path>.*))?$', _serve_ui, {'app': app}, name=app))
    return patterns


urlpatterns.extend(_ui_patterns())
handler404 = page_not_found
