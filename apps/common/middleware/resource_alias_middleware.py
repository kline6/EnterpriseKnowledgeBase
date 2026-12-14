# coding=utf-8
"""
@project: kline
@Author: kline
@file: resource_alias_middleware.py
@date: 2026/12/11 17:20
@desc: 企业版「资源管理 / 共享资源」入口别名。企业版的多工作区资源视图未随社区版开源，
       这里把它们映射到默认工作区（default）下已有的同构资源接口，保证界面可用，
       数据仍存放在默认工作区。
"""
import re

from django.http import QueryDict

SOURCE_SEGMENTS = ('application', 'knowledge', 'tool', 'model')


class ResourceAliasMiddleware:
    """把 /<admin>/api/system/resource/<seg>/... 与
    /<admin>/api/system/shared/workspace/<wid>/<seg>/...
    透明重写为 /<admin>/api/workspace/default/<seg>/...（默认工作区）。"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info
        rewritten = self._rewrite(path)
        if rewritten is not None:
            request.original_api_path = request.path
            request.path = request.path.removesuffix(path) + rewritten
            request.path_info = rewritten
            request.META['PATH_INFO'] = rewritten
            self._ensure_query_defaults(request, path)
        return self.get_response(request)

    @staticmethod
    def _ensure_query_defaults(request, origin_path):
        """Only resource list endpoints need the workspace's folder and scope defaults."""
        if request.method != 'GET' or not re.search(r'/api/system/(?:resource|shared)/', origin_path):
            return
        tail = request.path_info.partition('/api/workspace/default/')[2]
        if not re.fullmatch(r'(?:knowledge|tool)(?:/[0-9]+/[0-9]+)?|tool/tool_list', tail):
            return
        query = request.GET.copy()
        if not query.get('folder_id'):
            query['folder_id'] = 'default'
        if tail.startswith('tool') and not query.get('scope'):
            query['scope'] = 'WORKSPACE'
        if query != request.GET:
            # Keep previously parsed GET and the WSGI/ASGI query string consistent.
            request.META['QUERY_STRING'] = query.urlencode()
            request.GET = QueryDict(request.META['QUERY_STRING'], encoding=request.encoding)

    @classmethod
    def _rewrite(cls, path):
        # 前端系统设置里的工作空间接口带 system 前缀，后端实现挂在 workspace 下
        if re.search(r'/api/system/workspace(?:/|$)', path):
            return path.replace('/api/system/workspace', '/api/workspace', 1)
        marker = '/api/system/resource/'
        if marker in path:
            head, _, tail = path.partition(marker)
            seg, rest = cls._split(tail)
            if seg is not None:
                if seg.lower() == 'model':
                    return cls._rewrite_model(head, rest)
                return '%s/api/workspace/default/%s%s' % (head, seg, rest)
            return None
        marker = '/api/system/shared/workspace/'
        if marker in path:
            head, _, tail = path.partition(marker)
            # tail: <workspace_id>/<seg>/...
            head_part, _, rest0 = tail.partition('/')
            if not rest0:
                return None
            seg, rest = cls._split(rest0)
            if seg is not None:
                return '%s/api/workspace/default/%s%s' % (head, seg, rest)
            return None
        # 不带 workspace 段的共享资源接口：/api/system/shared/<seg>/...
        marker = '/api/system/shared/'
        if marker in path:
            head, _, tail = path.partition(marker)
            seg, rest = cls._split(tail)
            if seg is not None:
                return '%s/api/workspace/default/%s%s' % (head, seg, rest)
        return None

    @staticmethod
    def _rewrite_model(head, rest):
        """模型资源：分页列表由 system_manage 的分页视图提供，其余复用默认工作区的模型接口。"""
        parts = [p for p in rest.split('/') if p]
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            # /system/resource/model/<current_page>/<page_size> 交给分页视图
            return None
        if parts == ['model_list']:
            return '%s/api/workspace/default/model_list' % head
        return '%s/api/workspace/default/model%s' % (head, rest)

    @staticmethod
    def _split(tail):
        """返回 (seg, rest)。文件夹接口只认大写资源段，列表/详情接口只认小写。"""
        seg, _, rest = tail.partition('/')
        rest = '/' + rest if rest else ''
        if seg in ('resource_mapping', 'mapping_resource') and re.fullmatch(
            r'/(?:APPLICATION|KNOWLEDGE|TOOL|MODEL)/[^/]+/[0-9]+/[0-9]+', rest
        ):
            return seg, rest
        lower = seg.lower()
        if lower not in SOURCE_SEGMENTS:
            return None, ''
        if re.fullmatch(r'/folder(?:/[^/]+)?', rest) and seg.islower():
            seg = seg.upper()
        return seg, rest
