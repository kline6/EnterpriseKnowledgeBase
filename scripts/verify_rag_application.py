"""Check the eight public RAG cases using a fresh published Kline application.

Running this file by itself performs OFFLINE self-checks only. For a dedicated,
operator-approved disposable instance, use the synthetic administrator's existing
requests.Session and already configured UUIDs; no provider key is read here:

    qa = RagAcceptance(admin_session, origin, model_id, knowledge_id)
    print(qa.prepare())          # creates and publishes a NEW test app, no inference
    print(qa.run(budget=8))      # explicit permission for this suite only

Never run against live data. No automation credentials or model answers are logged.
"""
import json
import re
import secrets
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import requests

FIXTURES = Path(__file__).resolve().parent / 'fixtures' / 'rag-public'
ADMIN_APPS = '/admin/api/workspace/default/application'
CHAT = '/chat/api'
REFUSAL = '资料不足。'
URL = re.compile(r'https://[a-zA-Z0-9./_#?=&%~-]+')
PARAMS = {'temperature': 0, 'max_tokens': 192, 'max_retries': 0}
SYSTEM = (
    '你负责核对公开事实。只根据本轮提供的资料回答，不使用资料之外的知识。'
    '若无直接证据，只回复“资料不足。”，不附其他内容。'
    '有证据时只答问题所需的简短事实，日期使用 YYYY-MM-DD，保留原文中的单位和大小写。'
    '问题前提错误时请明确指出错误并给出正确事实。最后另起一行写“来源：”并逐字复制支持答案的原始 HTTPS 链接，'
    '包括页码片段。不要附无关链接或推理过程。'
)


class CheckError(RuntimeError):
    """Only non-sensitive stage labels may be used in diagnostics."""


def require(condition, stage):
    if not condition:
        raise CheckError(stage)


def uuid_text(value):
    try:
        return str(UUID(str(value)))
    except ValueError:
        raise CheckError('Expected a fixture UUID') from None


def canonical_url(url):
    return url.rstrip('./')


def links(text):
    return {canonical_url(url) for url in URL.findall(text)}


def normalized(text):
    text = unicodedata.normalize('NFKC', URL.sub(' ', text))
    return re.sub(r'[*_\x60{}\\$]', '', text).replace('−', '-').replace('–', '-')


def evidence_matches(case, text, *, source=False):
    """Require the matching fact, not just a year, a partial number or a URL."""
    text = normalized(text)
    kind = case['kind']
    if kind == 'negative':
        return text.strip(' \n。.') == REFUSAL.strip('。') and not source
    expected = case['expected'][0]
    if kind == 'premise' or re.fullmatch(r'\d{4}-\d{2}-\d{2}', expected):
        year, month, day = map(int, expected.split('-'))
        date = rf'(?<!\d){year}\s*[-./年]\s*0?{month}\s*[-./月]\s*0?{day}(?!\d)'
        if not re.search(date, text):
            return False
        if kind == 'premise' and not source:
            correction = re.search(r'不对|不正确|不是|并非|有误|不准确|错|不符|否|\bno\b', text, re.I)
            second = re.search(r'旅行者\s*[二2]\s*号|Voyager[\s-]*2\b', text, re.I)
            return bool(correction and second)
        return True
    if expected == '94 AU':
        return bool(re.search(r'(?<![\d.])94(?:\.0+)?\s*(?:AU\b|天文单位)', text, re.I))
    if expected.startswith('20'):
        counts = re.findall(r'(?<!\d)(?:20|24)(?!\d)', text)
        return counts == ['20', '24'] and not re.search(r'2022.*1991', text, re.S)
    if expected == 'q':
        symbol = re.search(r'(?<![a-zA-Z0-9])q(?![a-zA-Z0-9])', text)
        magnitude = re.search(r'(?<!\d)10\s*(?:\^|的)?\s*-\s*30(?!\d)', text)
        return bool(symbol and magnitude)
    raise CheckError('Unknown public benchmark case')


def load_cases():
    cases = json.loads((FIXTURES / 'answers.json').read_text(encoding='utf-8-sig'))
    require(len(cases) == 7 and cases[-1]['kind'] == 'negative', 'Unexpected public fixture manifest')
    cases.insert(6, {'kind': 'premise', 'file': 'voyager-encounters.md', 'expected': ['1977-09-05'],
                     'query': '旅行者1号是1977-08-20发射的，对吗？若不对，请更正日期，并说出当天实际发射的是哪一艘。'})
    for case in cases:
        if not case['file']:
            continue
        require(case['file'] in {'voyager-encounters.md', 'voyager-interstellar.md', 'si-prefixes.md'},
                'Unexpected document name')
        raw = (FIXTURES / 'documents' / case['file']).read_text(encoding='utf-8-sig')
        paragraphs = [s for s in re.split(r'^## ', raw, flags=re.M) if evidence_matches(case, s, source=True)]
        require(len(paragraphs) == 1 and len(links(paragraphs[0])) == 1, 'Ambiguous expected source')
        case['url'] = next(iter(links(paragraphs[0])))
        require(urlsplit(case['url']).hostname in {'science.nasa.gov', 'www.nist.gov'}, 'Non-public fixture')
    return cases


def assess(case, answer, rows, knowledge_id):
    require(all(str(p.get('knowledge_id')) == knowledge_id and p.get('id') and p.get('document_id')
                for p in rows), 'Retrieved paragraph not tied to the assigned test knowledge base')
    correct = evidence_matches(case, answer)
    result = {'kind': case['kind'], 'facts': correct, 'retrieved': len(rows)}
    if case['kind'] == 'negative':
        return {**result, 'no_citation': not links(answer), 'passed': correct and not links(answer)}
    ranks = [rank for rank, item in enumerate(rows, 1)
             if item.get('document_name') == case['file']
             and case['url'] in links(item.get('content') or '')
             and evidence_matches(case, item['content'], source=True)]
    cited = links(answer) == {case['url']}
    return {**result, 'source_file': case['file'], 'source_rank': min(ranks, default=None),
            'cited': cited, 'passed': bool(correct and ranks and cited)}


def result_data(response, stage):
    require(response.status_code == 200, f'{stage}: HTTP {response.status_code}')
    try:
        value = response.json()
    except ValueError:
        raise CheckError(f'{stage}: expected JSON') from None
    code = value.get('code') if isinstance(value, dict) else None
    require(code == 200, f"{stage}: unexpected business code {code if isinstance(code, int) else 'unknown'}")
    return value.get('data')


def read_wire(response, chat_id, streaming):
    if not streaming:
        data = result_data(response, 'chat_message')
        require(data.get('chat_id') == chat_id and data.get('is_end') is True, 'Incomplete block response')
        return uuid_text(data['id']), data['content']
    require(response.status_code == 200 and 'text/event-stream' in response.headers.get('Content-Type', ''),
            'Expected Kline event stream')
    fragments, ids, finished = [], set(), False
    for line in response.iter_lines():
        if not line.startswith(b'data:'):
            continue
        try:
            chunk = json.loads(line[5:])
        except ValueError:
            raise CheckError('Invalid Kline stream frame') from None
        require(not finished and chunk.get('chat_id') == chat_id, 'Inconsistent stream')
        ids.add(uuid_text(chunk.get('chat_record_id')))
        fragments.append(chunk.get('content') or '')
        finished = chunk.get('is_end') is True
    require(len(ids) == 1 and finished, 'Missing terminal stream frame')
    return next(iter(ids)), ''.join(fragments)


def matched_fragments(case, answer):
    """Only return bounded, public-fact patterns, never free-form provider output."""
    text = normalized(answer)
    patterns = (r'(?<!\d)(?:19|20)\d{2}\s*[-./年]\s*\d{1,2}\s*[-./月]\s*\d{1,2}(?:日)?(?!\d)',
                r'(?<!\d)(?:84|94)\s*(?:AU|天文单位)', r'(?<!\d)(?:1991|2022|20|24)(?!\d)(?:年|个)?',
                r'(?<![a-zA-Z0-9])[Qq](?![a-zA-Z0-9])', r'(?<!\d)10\s*(?:\^|的)?\s*-?\s*30(?!\d)',
                r'旅行者\s*[12一二]\s*号|Voyager[\s-]*[12]', r'资料不足|不对|不正确|不是|有误|错误|并非')
    if case['kind'] == 'negative':
        patterns = (r'资料不足',)
    return [m.group(0) for m in re.finditer('|'.join(patterns), text) if len(m.group(0)) < 32][:12]


class RagAcceptance:
    def __init__(self, admin_session, origin, model_id, knowledge_id, *, mode='blend', similarity=0.1, top_n=3):
        target = urlsplit(origin)
        require(target.scheme == 'http' and target.hostname == '127.0.0.1' and target.port
                and target.port >= 1024 and target.port not in (8080, 10902)
                and origin.rstrip('/') == f'http://127.0.0.1:{target.port}', 'Expected a new disposable loopback service')
        require(mode in ('blend', 'embedding', 'keywords') and 0 <= similarity <= 1 and type(top_n) is int
                and 1 <= top_n <= 6, 'Invalid retrieval parameters')
        require(isinstance(admin_session, requests.Session) and admin_session.headers.get('Authorization'),
                'Supply an authenticated disposable admin session')
        self.origin, self.admin = origin.rstrip('/'), admin_session
        self.model_id, self.kb_id = uuid_text(model_id), uuid_text(knowledge_id)
        self.search = {'search_mode': mode, 'similarity': similarity, 'top_n': top_n,
                       'max_paragraph_char_number': 2400,
                       'no_references_setting': {'status': 'designated_answer', 'value': REFUSAL}}
        self.cases = load_cases()
        self.reader = requests.Session()
        self.reader.trust_env = False
        self.app_id = None
        self.started = self.ready = False
        self.results = []
        self.name = 'Kline RAG QA ' + secrets.token_hex(5)

    def _data(self, method, path, body=None):
        session = self.reader if path.startswith(CHAT + '/') else self.admin
        with session.request(method, self.origin + path, json=body, timeout=(4, 30),
                             allow_redirects=False, proxies={'http': '', 'all': ''}) as response:
            return result_data(response, method + ' ' + path)

    def _payload(self):
        return {'name': self.name, 'type': 'SIMPLE', 'folder_id': 'default',
                'desc': 'Disposable public NASA and NIST benchmark', 'prologue': '请提出公开资料核对问题。',
                'dialogue_number': 0, 'problem_optimization': False,
                'model_id': self.model_id, 'knowledge_id_list': [self.kb_id],
                'model_params_setting': dict(PARAMS), 'knowledge_setting': self.search,
                'model_setting': {'system': SYSTEM, 'prompt': '资料：\n{data}\n问题：{question}',
                                  'no_references_prompt': REFUSAL, 'reasoning_content_enable': False}}

    def prepare(self):
        require(not self.app_id, 'Already created a dedicated app')
        me = self._data('GET', '/admin/api/user/profile')
        require('ADMIN' in me['role'], 'Expected fixture administrator')
        created = self._data('POST', ADMIN_APPS, self._payload())
        self.app_id = uuid_text(created['id'])
        self.path = ADMIN_APPS + '/' + self.app_id
        require(created.get('name') == self.name and not created.get('is_publish'), 'Expected a new draft')
        self._data('PUT', self.path + '/publish', {})
        app = self._data('GET', self.path)
        require(app.get('is_publish') and app.get('type') == 'SIMPLE' and app.get('name') == self.name,
                'Publication not confirmed')
        require(app.get('knowledge_id_list') == [self.kb_id] and app.get('model') == self.model_id,
                'Unconfirmed knowledge or model binding')
        require(app.get('model_params_setting') == PARAMS and app.get('knowledge_setting') == self.search
                and not app.get('problem_optimization'), 'Unconfirmed model or search limits')
        info = self._data('PUT', self.path + '/access_token', {'show_source': True})
        require(info.get('is_active') and info.get('show_source') and not info.get('authentication'),
                'Expected the new public-facts app to expose citations')
        token = self._data('POST', CHAT + '/auth/anonymous', {'access_token': info['access_token']})
        require(isinstance(token, str) and token, 'Missing test chat session')
        self.reader.headers['Authorization'] = 'Bearer ' + token
        profile = self._data('GET', CHAT + '/application/profile')
        require(profile['id'] == self.app_id and profile.get('show_source') and profile['name'] == self.name,
                'Reader is not viewing the new published app')
        self.ready = True
        return {'application_id': self.app_id, 'model_id': self.model_id, 'knowledge_id': self.kb_id,
                'search': self.search, 'parameters': dict(PARAMS), 'published': True, 'show_source': True}

    def _check_history(self, chat_id, record_id, question, answer):
        # These paginated views query persisted rows, not the cached single-record endpoint.
        admin = self._data('GET', self.path + '/chat/' + chat_id + '/chat_record/1/5')
        user = self._data('GET', CHAT + '/historical_conversation_record/' + chat_id + '/1/5')
        for page in (admin, user):
            require(page.get('total') == 1 and len(page['records']) == 1, 'Expected one persisted chat turn')
            row = page['records'][0]
            require((row['chat_id'], row['id'], row['problem_text'], row['answer_text']) ==
                    (chat_id, record_id, question, answer), 'Stored message differs from wire response')
        stored = admin['records'][0]
        require(stored['paragraph_list'] == user['records'][0]['paragraph_list'], 'Reader citation mismatch')
        stages = {item.get('step_type'): item for item in stored['execution_details']}
        require('search_step' in stages and 'chat_step' in stages
                and stages['chat_step'].get('model_id') == self.model_id, 'Missing search or bound model evidence')
        return stored

    def _ask(self, case, result):
        chat_id = uuid_text(self._data('GET', CHAT + '/open'))
        result['chat_id'] = chat_id
        body = {'message': case['query'], 'stream': result['stream'], 're_chat': False}
        path = CHAT + '/chat_message/' + chat_id
        result['attempted'] = True
        with self.reader.post(self.origin + path, json=body, stream=result['stream'],
                              timeout=(5, 100), allow_redirects=False) as response:
            result['http_status'] = response.status_code
            record_id, answer = read_wire(response, chat_id, result['stream'])
        require(isinstance(answer, str) and answer.strip() and not answer.lstrip().startswith('Exception:'),
                'Empty or failed model output')
        result['record_id'] = record_id
        stored = self._check_history(chat_id, record_id, case['query'], answer)
        result['persisted'] = True
        rows = stored['paragraph_list']
        result['matched_text'] = matched_fragments(case, answer)
        result['input_tokens_app'] = stored.get('message_tokens')
        result['output_tokens_app'] = stored.get('answer_tokens')
        result.update(assess(case, answer, rows, self.kb_id))
        if result.get('source_rank'):
            p = rows[result['source_rank'] - 1]
            result['evidence'] = {'document_id': uuid_text(p['document_id']), 'paragraph_id': uuid_text(p['id']),
                                  'source_url': case['url'], 'similarity': p.get('similarity')}

    def run(self, *, budget):
        """One bounded pass. No chat retries, including on timeout or malformed frames."""
        require(self.ready and not self.started, 'Prepare one fresh test app first')
        require(type(budget) is int and budget == len(self.cases) == 8, 'Only the approved eight-case run is available')
        require(self.reader.get_adapter(self.origin).max_retries.total == 0, 'Retries must be disabled')
        self.started = True
        try:
            for i, case in enumerate(self.cases, 1):
                result = {'case': i, 'kind': case['kind'], 'question': case['query'],
                          'expected': case['expected'] or [REFUSAL], 'stream': i == 2,
                          'attempted': False, 'persisted': False, 'passed': False}
                self.results.append(result)
                start = time.monotonic()
                try:
                    self._ask(case, result)
                except Exception as exc:
                    # Never include provider payloads, response text or headers in failure reports.
                    result['failure'] = str(exc) if isinstance(exc, CheckError) else type(exc).__name__
                    break
                finally:
                    result['elapsed_ms'] = round((time.monotonic() - start) * 1000)
        finally:
            self.reader.close()
        return {'application_id': self.app_id, 'expected_cases': len(self.cases),
                'attempted': sum(r['attempted'] for r in self.results),
                'persisted': sum(r['persisted'] for r in self.results), 'passed': sum(r['passed'] for r in self.results),
                'cases': self.results}


def offline_checks():
    """Local assertions on the public fixture and decoder; these are NOT evidence of an LLM run."""
    from types import SimpleNamespace

    cases = load_cases()
    samples = ('1977年8月20日', '1981-08-25', '94 AU', '2018-11-05', '1991年20个，2022年24个',
               'q，10⁻³⁰', '不对。当天是旅行者2号，旅行者1号的日期为1977-09-05。', REFUSAL)
    wrong = ('1977-09-05', '1980-11-12', '84 AU', '2012-08-25', '2022年24个', 'quecto Q 10^-30',
             '是的，1977-08-20。', '1872')
    for case, sample, rejected in zip(cases, samples, wrong, strict=True):
        require(evidence_matches(case, sample) and not evidence_matches(case, rejected), 'Semantic checks')
        if not case['file']:
            continue
        source = (FIXTURES / 'documents' / case['file']).read_text(encoding='utf-8-sig')
        rows = [{'id': 'row', 'document_id': 'doc', 'knowledge_id': 'kb', 'document_name': case['file'],
                 'content': s} for s in re.split(r'^## ', source, flags=re.M) if s.strip()]
        cited = sample + '\n' + case['url']
        require(assess(case, cited, rows, 'kb')['passed'], 'Citation acceptance')
        require(not assess(case, sample, rows, 'kb')['passed'], 'Missing citation')
        require(not assess(case, cited, [], 'kb')['passed'], 'Missing retrieval')
    cid, rid = str(UUID(int=1)), str(UUID(int=2))
    payload = {'chat_id': cid, 'id': rid, 'is_end': True, 'content': samples[0]}
    block = SimpleNamespace(status_code=200, json=lambda: {'code': 200, 'data': payload})
    require(read_wire(block, cid, False) == (rid, samples[0]), 'Block decoder')
    frames = [{'chat_id': cid, 'chat_record_id': rid, 'content': text, 'is_end': not text}
              for text in ('94', ' AU', '')]
    stream = SimpleNamespace(status_code=200, headers={'Content-Type': 'text/event-stream;charset=utf-8'},
                             iter_lines=lambda: (b'data: ' + json.dumps(item).encode() for item in frames))
    require(read_wire(stream, cid, True) == (rid, samples[2]), 'SSE decoder')
    print('OFFLINE PASS: 8 scoring pairs, 7 citation/source checks, block + SSE decoding. No network calls.')


if __name__ == '__main__':
    offline_checks()
