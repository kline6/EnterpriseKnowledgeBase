"""Published vs draft, conditional path, saved SSE and zero-provider checks.

Requires a disposable loopback Kline instance and a synthetic admin session.
No model is bound, no outside request is made, and no existing app is edited.
Run from repository root: from scripts.verify_rag_workflow import run_free
"""
import json
import secrets
from time import monotonic
from urllib.parse import urlsplit

import requests

if __package__:
    from .verify_rag_application import ADMIN_APPS, CHAT, REFUSAL, read_wire, require, result_data, uuid_text
else:
    from verify_rag_application import ADMIN_APPS, CHAT, REFUSAL, read_wire, require, result_data, uuid_text


def node(label, kind, data=None, fields=(), x=0, y=0):
    config = {'fields': [{'label': f, 'value': f} for f in fields], 'globalFields': []}
    return {'id': label, 'type': kind, 'x': x, 'y': y,
            'properties': {'stepName': label, 'condition': 'AND', 'node_data': data or {}, 'config': config}}


def edge(start, end, branch=''):
    return {'id': start + '-' + branch + '-' + end, 'type': 'app-edge', 'properties': {},
            'sourceNodeId': start, 'targetNodeId': end, 'targetAnchorId': end + '_left',
            'sourceAnchorId': start + ('_' + branch if branch else '') + '_right'}


def graph(name, version, *, start_only=False, disconnected=False, renamed=False):
    items = [node('base-node', 'base-node', {'name': name, 'desc': 'Conditional fixture', 'prologue': 'QA'}),
             node('start-node', 'start-node', fields=('question',), y=350)]
    edges = []
    if not start_only:
        test = {'field': ['start-node', 'old_question' if renamed else 'question'], 'compare': 'eq', 'value': 'Mars'}
        branches = [{'id': 'a1', 'type': 'IF', 'condition': 'and', 'conditions': [test]},
                    {'id': 'b2', 'type': 'ELSE', 'condition': 'and', 'conditions': []}]
        items.append(node('router', 'condition-node', {'branch': branches}, ('branch_name',), 400, 350))
        edges.append(edge('start-node', 'router'))
        for key, reply, branch, y in (('match', 'Mars', 'a1', 150), ('fallback', 'No source', 'b2', 550)):
            items.append(node(key, 'reply-node', {'reply_type': 'content', 'fields': [], 'is_result': True,
                                                  'content': f'{reply} V{version}'}, ('answer',), 800, y))
            if key != 'fallback' or not disconnected:
                edges.append(edge('router', key, branch))
    return {'nodes': items, 'edges': edges}


def read_turn(response, chat_id, stream, summary, started):
    summary['http'] = response.status_code
    summary['headers_ms'] = round((monotonic() - started) * 1000)
    if not stream:
        return read_wire(response, chat_id, False)
    require(response.status_code == 200 and 'text/event-stream' in response.headers.get('Content-Type', ''),
            'SSE content type or HTTP failure')
    record_ids, text, terminal, frame_count = set(), [], False, 0
    for line in response.iter_lines(chunk_size=1):
        if not line.startswith(b'data:'):
            continue
        frame = json.loads(line[5:])
        frame_count += 1
        require(not terminal and frame['chat_id'] == chat_id, 'Unexpected SSE frame after terminal or wrong chat')
        record_ids.add(uuid_text(frame['chat_record_id']))
        delta = frame.get('content') or ''
        if delta and 'first_text_ms' not in summary:
            summary['first_text_ms'] = round((monotonic() - started) * 1000)
        text.append(delta)
        terminal = frame.get('is_end') is True
        if frame.get('error') or frame.get('code') == 500 or frame.get('node_status') == 'ERROR':
            summary.update(terminal=terminal, explicit_error=True)
            require(False, 'Explicit SSE error')
    summary.update(frames=frame_count, terminal=terminal)
    require(len(record_ids) == 1 and terminal, 'Missing SSE terminal or inconsistent record')
    return record_ids.pop(), ''.join(text)


class App:
    """One freshly created application; all writes stay inside this app."""
    def __init__(self, session, origin, label):
        parsed = urlsplit(origin)
        require(parsed.hostname == '127.0.0.1' and parsed.scheme == 'http' and parsed.port
                and parsed.port >= 1024 and parsed.port not in (10902, 8080)
                and origin == f'http://127.0.0.1:{parsed.port}', 'Use a new disposable loopback service')
        require(isinstance(session, requests.Session) and session.headers.get('Authorization'),
                'Use a synthetic admin session')
        self.origin, self.admin = origin, session
        self.reader = requests.Session()
        self.reader.trust_env = False
        self.name = 'Kline QA ' + label + ' ' + secrets.token_hex(5)
        self.app_id = None
        self.turns = {}
        self.results = []

    def data(self, method, path, body=None):
        session = self.reader if path.startswith(CHAT + '/') else self.admin
        with session.request(method, self.origin + path, json=body, allow_redirects=False, timeout=(4, 60),
                             proxies={'http': '', 'all': ''}) as response:
            return result_data(response, method + ' ' + path)

    def create(self, payload):
        require(self.app_id is None, 'This client already owns an app')
        require('ADMIN' in self.data('GET', '/admin/api/user/profile')['role'], 'Synthetic admin required')
        result = self.data('POST', ADMIN_APPS, {**payload, 'name': self.name, 'folder_id': 'default'})
        require(result['name'] == self.name and not result.get('is_publish'), 'Expected a dedicated new draft')
        self.app_id = uuid_text(result['id'])
        self.path = ADMIN_APPS + '/' + self.app_id

    def reader_login(self, sources=False):
        info = self.data('PUT', self.path + '/access_token', {'show_source': True}) if sources else self.data(
            'GET', self.path + '/access_token')
        require(info['is_active'] and not info.get('authentication'), 'Unexpected reader settings')
        self.reader.headers.pop('Authorization', None)
        self.reader.cookies.clear()
        token = self.data('POST', CHAT + '/auth/anonymous', {'access_token': info['access_token']})
        self.reader.headers['Authorization'] = 'Bearer ' + token
        profile = self.data('GET', CHAT + '/application/profile')
        require(profile['id'] == self.app_id and profile['name'] == self.name and
                (not sources or profile.get('show_source')), 'Published profile mismatch')

    def publish(self):
        self.data('PUT', self.path + '/publish', {})
        snapshot = self.data('GET', self.path)
        require(snapshot['is_publish'] and snapshot['name'] == self.name, 'Not published')
        return snapshot

    def check_rejected(self, expected_marker):
        with self.admin.put(self.origin + self.path + '/publish', json={}, timeout=(4, 30), allow_redirects=False,
                            proxies={'http': '', 'all': ''}) as response:
            result = response.json()
            require(response.status_code in (200, 400, 500) and result['code'] in (400, 500) and
                    expected_marker in str(result.get('message', '')), 'Expected specific graph validation error')
            require(not self.data('GET', self.path)['is_publish'], 'Invalid draft was published')
            return {'http': response.status_code, 'code': result['code'], 'rejected': expected_marker}

    def history(self, chat_id, record_id, question, answer):
        expected = self.turns.get(chat_id, []) + [(record_id, question, answer)]
        admin = self.data('GET', f'{self.path}/chat/{chat_id}/chat_record/1/10')
        reader = self.data('GET', f'{CHAT}/historical_conversation_record/{chat_id}/1/10')
        for page in (admin, reader):
            entries = [(r['id'], r['problem_text'], r['answer_text']) for r in page['records'] if r['chat_id'] == chat_id]
            require(page['total'] == len(expected) and sorted(entries) == sorted(expected),
                    'Saved chat differs from observed conversation')
        self.turns[chat_id] = expected
        row, visible = [next(r for r in page['records'] if r['id'] == record_id) for page in (admin, reader)]
        require(row.get('paragraph_list', []) == visible.get('paragraph_list', []), 'Visible source mismatch')
        return row

    def ask(self, question, *, stream=False, chat_id=None, label=''):
        chat_id = uuid_text(chat_id or self.data('GET', CHAT + '/open'))
        summary = {'label': label, 'chat_id': chat_id, 'stream': stream, 'attempted': True, 'passed': False}
        self.results.append(summary)
        start = monotonic()
        with self.reader.post(f'{self.origin}{CHAT}/chat_message/{chat_id}', stream=stream, allow_redirects=False,
                              json={'message': question, 'stream': stream, 're_chat': False},
                              timeout=(5, 100)) as response:
            record_id, answer = read_turn(response, chat_id, stream, summary, start)
        summary.update(record_id=record_id, response_ms=round((monotonic() - start) * 1000))
        require(answer.strip() and not answer.lstrip().startswith('Exception:'), 'Blank or failed response')
        row = self.history(chat_id, record_id, question, answer)
        details = sorted(row['execution_details'], key=lambda n: n.get('index', 0))
        summary.update(persisted=True, history_rows=len(self.turns[chat_id]),
                       nodes=[item.get('type') or item.get('step_type') for item in details],
                       input_tokens_app=row.get('message_tokens'), output_tokens_app=row.get('answer_tokens'))
        require(details and all(item.get('status') == 200 for item in details), 'Stored node error')
        return summary, row, answer


def workflow_checks(app):
    app.create({'type': 'WORK_FLOW', 'work_flow': graph(app.name, 1, start_only=True),
                'desc': 'Non-billable workflow fixture', 'prologue': 'QA'})
    rejects = [app.check_rejected('start-node')]
    app.data('PUT', app.path, {'work_flow': graph(app.name, 1, disconnected=True)})
    rejects.append(app.check_rejected('ELSE'))
    app.data('PUT', app.path, {'work_flow': graph(app.name, 1)})
    app.publish()
    app.reader_login()
    # Save a different, still valid draft. Readers must keep using the prior published graph.
    app.data('PUT', app.path, {'work_flow': graph(app.name, 2, renamed=True)})
    draft = app.data('GET', app.path)['work_flow']
    require(draft['nodes'][-1]['properties']['node_data']['content'] == 'No source V2', 'Draft not saved')
    for idx, (question, answer, branch) in enumerate([
        ('Mars', 'Mars V1', 'IF'), ('Venus', 'No source V1', 'ELSE'),
        ('Mars', 'No source V2', 'ELSE'), ('Mars', 'Mars V3', 'IF')
    ]):
        if idx == 3:
            app.data('PUT', app.path, {'work_flow': graph(app.name, 3)})
        if idx >= 2:
            # Stale variable resolves to the fallback on V2. Repairing it restores V3's positive branch.
            app.publish()
            app.reader_login()
        result, row, text = app.ask(question, stream=idx != 0, label='workflow-' + str(idx + 1))
        nodes = {n['type']: n for n in row['execution_details']}
        require(result['nodes'] == ['start-node', 'condition-node', 'reply-node'] and text == answer and
                nodes['condition-node']['branch_name'] == branch and nodes['reply-node']['answer'] == answer,
                'Unexpected graph path, branch, published version or answer')
        result.update(passed=True, branch=branch, answer=answer)
    return {'id': app.app_id, 'rejections': rejects, 'turns': app.results}


def no_context(app):
    app.create({'type': 'SIMPLE', 'desc': 'No model and no knowledge base', 'prologue': 'No context QA',
                'dialogue_number': 0,
                'model_id': None, 'knowledge_id_list': [], 'problem_optimization': False,
                'knowledge_setting': {'search_mode': 'embedding', 'top_n': 1, 'similarity': 1.0,
                                      'max_paragraph_char_number': 500,
                                      'no_references_setting': {'status': 'designated_answer', 'value': REFUSAL}},
                'model_setting': {'prompt': '{data}\n{question}', 'no_references_prompt': REFUSAL}})
    saved = app.publish()
    require(not saved['knowledge_id_list'] and not saved['model'], 'Unexpected resources in no-model fixture')
    app.reader_login(sources=True)
    for stream in (False, True):
        result, row, text = app.ask('What year was Yellowstone established?', stream=stream, label='empty-context')
        steps = {n.get('step_type'): n for n in row['execution_details']}
        require(text == REFUSAL and not row['paragraph_list'] and not steps['search_step']['paragraph_list']
                and steps['chat_step']['model_id'] in ('None', None) and not row['message_tokens']
                and not row['answer_tokens'], 'Expected explicit no-context refusal with no model')
        result.update(passed=True, answer=REFUSAL, retrieved=0, bound_model=False)
    return {'id': app.app_id, 'turns': app.results}


def run_free(session, origin):
    results = {}
    for action in (workflow_checks, no_context):
        app = App(session, origin, action.__name__)
        try:
            results[action.__name__] = action(app)
        finally:
            app.reader.close()
    return results
