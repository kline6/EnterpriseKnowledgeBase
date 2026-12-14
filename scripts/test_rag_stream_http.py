"""Loopback HTTP regression: synthetic remote -> real SIMPLE generation -> Django.

Run from the project root: python -B -m scripts.test_rag_stream_http
No app settings, model credential, production URL, database or external traffic.
This is a component test: the remote, auth and history sink are synthetic.
"""
import json
import secrets
import sys
import threading
import time
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import Mock
from wsgiref.simple_server import WSGIRequestHandler, make_server

import requests
from django.conf import settings
from django.core.wsgi import get_wsgi_application
from django.urls import path
from langchain_core.messages import AIMessage, AIMessageChunk

from apps.application.test_simple_streaming import load_step
from scripts.verify_rag_application import require

urlpatterns = []
calls = []
history = []


class Remote(BaseHTTPRequestHandler):
    def do_GET(self):
        calls.append(self.path)
        if self.path == '/unavailable':
            self.send_response(503)
            self.end_headers()
            self.wfile.write(b'fixture unavailable; details must not be reflected')
            return
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        for text in ('', 'Mars ', '2020') if self.path == '/success' else ('', ' ', ''):
            self.wfile.write(b'data: ' + json.dumps({'text': text}).encode() + b'\n\n')
            self.wfile.flush()

    def log_message(self, *args):
        pass


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def serve(server):
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}'
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)
        require(not worker.is_alive(), 'Loopback server did not exit')


def generation(url, module, adapter):
    def get_chunks():
        with requests.Session() as session:
            session.trust_env = False
            with session.get(url, stream=True, timeout=(3, 5), allow_redirects=False) as response:
                response.raise_for_status()
                for line in response.iter_lines(chunk_size=1):
                    if line.startswith(b'data:'):
                        yield AIMessageChunk(content=json.loads(line[5:])['text'])

    def get_result(*unused, **kwargs):
        answer = ''.join(c.content for c in get_chunks())
        return AIMessage(content=answer), True

    def capture(*args, **kwargs):
        history.append((args[4], args[6].status))

    step = module.BaseChatStep()
    step.status, step.err_message = 200, ''
    step.context = {'start_time': time.time()}
    step.get_stream_result = lambda *args: (get_chunks(), True)
    step.get_block_result = get_result
    handler = Mock(handler=capture)
    model = Mock()
    model.get_num_tokens_from_messages.return_value = 8
    model.get_num_tokens.return_value = 2
    manager = Mock(debug=True, context={'start_time': time.time(), 'message_tokens': 0, 'answer_tokens': 0})
    manager.get_base_to_response.return_value = adapter
    return step, handler, model, manager


def run():
    require(not settings.configured, 'Use a standalone test process with no configured Django app')
    settings.configure(SECRET_KEY=secrets.token_hex(32), USE_I18N=False, ROOT_URLCONF=__name__,
                       ALLOWED_HOSTS=['127.0.0.1'], INSTALLED_APPS=[], MIDDLEWARE=[], DEBUG=False)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'apps'))
    from common.handle.impl.response.system_to_response import SystemToResponse
    module = load_step()

    with ExitStack() as stack:
        remote = stack.enter_context(serve(HTTPServer(('127.0.0.1', 0), Remote)))

        def view(request, case, mode):
            require(case in ('success', 'empty', 'unavailable') and mode in ('sse', 'block'), 'Unknown test')
            step, handler, model, manager = generation(remote + '/' + case, module, SystemToResponse())
            fn = step.execute_stream if mode == 'sse' else step.execute_block
            return fn([], 'own-chat', 'synthetic', handler, model, [], manager, model_setting={})

        urlpatterns.append(path('<str:case>/<str:mode>', view))
        django_url = stack.enter_context(serve(make_server('127.0.0.1', 0, get_wsgi_application(), handler_class=Quiet)))
        session = stack.enter_context(requests.Session())
        session.trust_env = False
        for case in ('success', 'empty', 'unavailable'):
            for mode in ('sse', 'block'):
                expected = 200 if case == 'success' else 500
                before = len(calls)
                with session.post(f'{django_url}/{case}/{mode}', stream=True, timeout=(4, 8),
                                  allow_redirects=False) as response:
                    if mode == 'sse':
                        require(response.status_code == 200 and 'text/event-stream' in response.headers['Content-Type'],
                                'Expected a real SSE transport')
                        frames = [json.loads(line[5:]) for line in response.iter_lines(chunk_size=1)
                                  if line.startswith(b'data:')]
                        require(sum(f['is_end'] for f in frames) == 1 and frames[-1]['is_end']
                                and frames[-1]['node_is_end'], 'Missing or repeated SSE terminal')
                        require(frames[-1].get('code', 200) == expected and
                                frames[-1].get('error', False) == (expected == 500), 'Wrong SSE outcome')
                        answer = ''.join(f['content'] for f in frames)
                    else:
                        require(response.status_code == expected and response.json()['code'] == expected,
                                'Wrong block outcome')
                        answer = response.json()['data']['content']
                    require(answer.strip() and not any(x in answer for x in ('503', 'fixture', '127.0.0.1')),
                            'Empty or raw remote response')
                    require(expected != 200 or answer == 'Mars 2020', 'Text mismatch')
                    require(len(history) == len(calls) == before + 1 and history[-1] == (answer, expected),
                            'History mismatch, duplicate call or repeated persistence')
                    print(case, mode, 'HTTP', response.status_code, 'business', expected, 'history=1')
    print('PASS: 6/6 HTTP component cases, both loopback services closed. No hosted model traffic.')


if __name__ == '__main__':
    run()
