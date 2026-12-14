# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： static_headers_middleware.py
    @date：2024/3/13 18:26
    @desc:
"""
import re
from html import escape

from django.utils.deprecation import MiddlewareMixin

from common.cache_data.application_access_token_cache import get_application_access_token
from kline.const import CONFIG


class ChatHeadersMiddleware(MiddlewareMixin):
    def process_response(self, request, response):
        prefix = CONFIG.get_chat_path().rstrip('/')
        if (request.method not in ('GET', 'HEAD') or response.status_code != 200 or response.streaming
                or response.get('Content-Type', '').partition(';')[0] != 'text/html'
                or not request.path_info.startswith(prefix + '/')):
            return response

        # Only a single chat room URL needs branding, not the SPA entry, public pages or static files.
        room = request.path_info[len(prefix) + 1:].rstrip('/')
        if '/' in room or room in ('', 'undefined', 'index.html', '404', 'no-service', 'api', 'api-doc'):
            return response
        application = get_application_access_token(room, True)
        if application is None:
            return response
        if application.get('white_active', False):
            white_list = application.get('white_list', [])
            response['Content-Security-Policy'] = f'frame-ancestors {" ".join(white_list)}'

        content = response.content.decode('utf-8')
        icon = escape(application.get('application_icon') or '')
        if icon:
            public = request.META.get('SCRIPT_NAME', '').rstrip('/') + prefix
            for old in ('./favicon.ico', escape(public + '/favicon.ico')):
                content = content.replace(f'href="{old}"', f'href="{icon}"', 1)
        title = escape(application.get('application_name') or '')
        if title:
            # Vite supplies a deployment-specific default title.
            content = re.sub(r'<title>[^<]*</title>', lambda _: f'<title>{title}</title>', content, count=1)
        response.content = content.encode('utf-8')
        return response
