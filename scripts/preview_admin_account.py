"""Disposable loopback admin preview. No persistent storage, service settings or external connections.

Run with --username <sample name> --port 0 --minutes 45 and provide a disposable
password at the prompt (or a single line on stdin). Pair the resulting API port
with the local admin preview server. Never use real credentials here.
"""
import argparse
import getpass
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import test_http_admin as qa


def configure(tmp):
    qa.ADMIN, qa.CHAT = '/admin', '/chat'
    username, initial = qa.configure(Path(tmp))

    from common import result
    from common.auth import TokenAuth
    from django.urls import clear_url_caches, path
    from kline.urls.web import urlpatterns
    from models_provider.models import Model
    from rest_framework.exceptions import PermissionDenied
    from rest_framework.views import APIView
    from users.models import User

    owner_id = User.objects.get(username=username).pk
    models = Model.objects.filter(user_id=owner_id)
    # The regular smoke-test setup omits application and analytics providers.
    # Supply only the read-only dashboard shapes for the sole synthetic owner.
    empty_page = {'records': [], 'total': 0, 'current_page': 1, 'page_size': 5}
    samples = {
        'application/1/200': {**empty_page, 'page_size': 200},
        'homepage/application/aggregation': {'total': 0, 'publish_count': 0, 'un_publish_count': 0},
        'homepage/knowledge/aggregation': {'total': 0, 'document_count': 0, 'failure_count': 0},
        'homepage/tool/aggregation': {'total': 0, 'custom_count': 0, 'workflow_count': 0},
        'homepage/model/aggregation': {
            'total': models.count(), 'llm_count': models.filter(model_type='LLM').count(), 'embedding_count': 0,
        },
        'homepage/monitoring/aggregation': [],
        'homepage/tokens/aggregation': 0,
        'homepage/chat_record/aggregation': 0,
        **{f'homepage/application/{name}_ranking/1/5': empty_page for name in ('tokens', 'question', 'user_tokens')},
    }

    class DashboardSample(APIView):
        authentication_classes = [TokenAuth]
        http_method_names = ['get']
        sample = None

        def get(self, request):
            if request.user.pk != owner_id:
                raise PermissionDenied()
            return result.success(self.sample)

    urlpatterns[:0] = [
        path('admin/api/workspace/default/' + route, DashboardSample.as_view(sample=data))
        for route, data in samples.items()
    ]
    clear_url_caches()
    return username, initial


def serve(username, password, port=0, minutes=45):
    if not username or not password or not 1 <= minutes <= 480 or not (port == 0 or 1024 < port < 65536):
        raise ValueError('Invalid disposable preview parameters')
    with TemporaryDirectory(prefix='kline-preview-') as tmp:
        identity, _ = configure(tmp)
        from django.core.wsgi import get_wsgi_application
        from users.models import User

        account = User.objects.get(username=identity)
        account.username = username
        account.set_password(password)
        account.save(update_fields=['username', 'password'])
        with patch('system_manage.views.display.DISPLAY_SETTING_FILE', str(Path(tmp) / 'display_setting.json')), \
                qa.running(qa.make_server(qa.LOOPBACK, port, get_wsgi_application(),
                                          handler_class=qa.QuietWSGI)) as bound:
            print(f'Local preview API ready on {qa.LOOPBACK}:{bound}, expires in {minutes} minutes.', flush=True)
            time.sleep(minutes * 60)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--username', default='demo-admin')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--minutes', type=int, default=45)
    options = parser.parse_args()
    value = (getpass.getpass('Disposable preview password: ') if sys.stdin.isatty()
             else sys.stdin.readline().rstrip('\r\n'))
    serve(options.username, value, options.port, options.minutes)
