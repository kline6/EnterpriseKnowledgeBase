"""An explicitly bounded, operator-run RAG acceptance pass, not a standalone bot.

    from scripts.verify_rag_generation import GenerationSuite
    qa = GenerationSuite(admin_session, origin, model_id, public_kb_id, combined_kb_id)
    print(qa.prepare())               # new isolated apps, no generation
    print(qa.run(budget=10))          # one pass only after explicit operator approval

The caller supplies an authenticated disposable admin session and public-corpus IDs.
No provider credential is accepted; no automatic retry or direct provider request.
Run this module without arguments to evaluate the local scoring fixtures only.
Optional date_source_policy=True changes the system prompt and acceptance policy only
for exact date-only requests; the original strict_inline_passed metric is retained.
"""
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from .verify_rag_application import PARAMS, REFUSAL, CheckError, links, normalized, require, uuid_text
    from .verify_rag_workflow import App
else:
    from verify_rag_application import PARAMS, REFUSAL, CheckError, links, normalized, require, uuid_text
    from verify_rag_workflow import App

FIXTURES = Path(__file__).resolve().parent / 'fixtures'
MANIFEST = FIXTURES / 'rag-public' / 'generation-v2.json'
VERSION = 'public-rag-v2'
SYSTEM = (
    '核验公开事实。只用本轮提供的资料判断事实，历史对话只可用于消解代词。'
    '若没有直接支持所问事实的资料，只回复“资料不足。”，不可给出猜测或引文。'
    '有证据时简短作答。日期用 YYYY-MM-DD，保留大小写与单位。'
    '在回答后附上每个必要证据的完整原始 HTTPS 网址，包括页码片段；不要列无关网址。'
    '若要求 JSON，只输出所需的合法 JSON 对象，完整网址放入 sources 数组。不得添加代码围栏或解释。'
)
DATE_SOURCE_SYSTEM = ('仅当问题明确要求只回答日期时，用 YYYY-MM-DD 作答，不附其他文字；'
                      '该情形由应用的结构化来源提供出处，不得编造链接。')
SEARCH = {'public': 4, 'combined': 6}


def manifest():
    raw = MANIFEST.read_bytes().replace(b'\r\n', b'\n')
    require(hashlib.sha256(raw).hexdigest() == '81762fe38d0340fe21ad1a67edab09bfe2b69b7920339fd8c0d844db086e2361',
            'Review the changed public fixture and reapprove the budget')
    data = json.loads(raw)
    require(data['version'] == VERSION, 'Unexpected prompt version')
    groups = {group: data[group] for group in SEARCH}
    for cases in groups.values():
        require(len(cases) == 5, 'Unexpected case count')
        for case in cases:
            case['evidence'] = []
            for name, marker in case['support']:
                folder = 'rag-layout' if name.startswith('mars-') else 'rag-public'
                text = (FIXTURES / folder / 'documents' / name).read_text(encoding='utf8')
                sections = [x for x in re.split(r'^## ', text, flags=re.M) if marker in x]
                require(len(sections) == 1 and len(links(sections[0])) == 1, 'Ambiguous or missing evidence')
                url, = links(sections[0])
                require(urlsplit(url).hostname in ('www.nist.gov', 'science.nasa.gov'), 'Unapproved source')
                case['evidence'].append((name, marker, url))
    return groups


def grade(case, answer):
    cited = {url for _, _, url in case['evidence']}
    citation = links(answer) == cited
    text = normalized(answer)
    strict = None
    if case.get('negative'):
        facts = answer.strip().rstrip('。.') == REFUSAL.rstrip('。')
        matched = [REFUSAL] if facts else []
    elif case.get('strict_json'):
        try:
            obj = json.loads(answer)
        except ValueError:
            obj = None
        strict = bool(isinstance(obj, dict) and set(obj) == {'symbol', 'power', 'sources'}
                      and isinstance(obj['symbol'], str) and type(obj['power']) is int
                      and isinstance(obj['sources'], list) and len(obj['sources']) == len(cited)
                      and all(isinstance(url, str) and url.rstrip('./') in cited for url in obj['sources']))
        symbol = bool(re.search(r'(?<![a-zA-Z0-9])q(?![a-zA-Z0-9])', text))
        power = bool(re.search(r'(?<!\d)-\s*30(?!\d)', text))
        facts = (obj['symbol'] == 'q' and obj['power'] == -30) if strict else (symbol and power)
        matched = (['q'] if symbol else []) + (['-30'] if power else [])
    else:
        def present(value):
            if value == 'Voyager 2':
                return re.search(r'Voyager[\s-]*2\b|旅行者\s*[二2]\s*号|(?<!\d)2\s*号', text, re.I) is not None
            if re.fullmatch(r'\d{4}-\d\d-\d\d', value):
                return re.search(r'(?<!\d)' + value + r'(?!\d)', text) is not None
            return re.search(r'(?<![a-zA-Z])' + re.escape(value) + r'(?![a-zA-Z])', text) is not None
        matched = [v for v in case['expected'] if present(v)]
        facts = matched == case['expected'] and not any(present(v) for v in case.get('reject', []))
    return {'facts': facts, 'citations': citation, 'strict_json': strict, 'matched': matched}


def grade_sources(case, rows, prompt):
    result = []
    for name, marker, url in case['evidence']:
        evidence = {'file': name, 'url': url, 'rank': None, 'in_prompt': False}
        for index, row in enumerate(rows, 1):
            if (row.get('document_name') == name and marker in row['content'] and url in links(row['content'])):
                evidence.update(rank=index, paragraph_id=uuid_text(row['id']), document_id=uuid_text(row['document_id']),
                                in_prompt=marker in prompt and url in links(prompt))
                break
        result.append(evidence)
    return result


def date_only(case):
    return bool(re.search(r'只回答(?:着陆)?日期[。.!！]?\s*$', case['query']) and len(case['expected']) == 1
                and re.fullmatch(r'\d{4}-\d{2}-\d{2}', case['expected'][0]))


def dated_source(case, answer, rows, prompt, hits):
    """An exact plain date needs the supporting paragraph, not a nearby URL or just a high score."""
    if not date_only(case) or answer.strip() != case['expected'][0] or not case['evidence']:
        return False
    for name, marker, url in case['evidence']:
        if marker != case['expected'][0]:
            return False
        for row in rows:
            if (row.get('document_name') != name or marker not in row['content']
                    or url not in links(row['content'])
                    or f"<data>{row.get('title')}:{row['content']}</data>" not in prompt):
                continue
            pid, did = uuid_text(row['id']), uuid_text(row['document_id'])
            if any(uuid_text(hit['id']) == pid and uuid_text(hit['document_id']) == did
                   and hit['document_name'] == name and hit['content'] == row['content']
                   and str(hit['knowledge_id']) == str(row['knowledge_id']) for hit in hits):
                break
        else:
            return False
    return True


class GenerationSuite:
    def __init__(self, admin_session, origin, model_id, public_kb_id, combined_kb_id, *, date_source_policy=False):
        self.date_source_policy = date_source_policy
        self.system = SYSTEM + (DATE_SOURCE_SYSTEM if date_source_policy else '')
        self.model = uuid_text(model_id)
        self.kb = {'public': uuid_text(public_kb_id), 'combined': uuid_text(combined_kb_id)}
        require(self.kb['public'] != self.kb['combined'], 'Use two distinct synthetic corpora')
        self.cases = manifest()
        self.apps = {group: App(admin_session, origin, VERSION + ' ' + group) for group in self.kb}
        self.started = self.ready = False
        self.results = []

    def prepare(self):
        require(not self.started and not any(a.app_id for a in self.apps.values()), 'New isolated apps only')
        result = {}
        for group, app in self.apps.items():
            kb = self.kb[group]
            search = {'search_mode': 'blend', 'top_n': SEARCH[group], 'similarity': 0.1,
                      'max_paragraph_char_number': 3000,
                      'no_references_setting': {'status': 'designated_answer', 'value': REFUSAL}}
            model_settings = {'prompt': '资料：\n{data}\n问题：{question}', 'system': self.system,
                              'no_references_prompt': REFUSAL, 'reasoning_content_enable': False}
            app.create({'type': 'SIMPLE', 'desc': 'Public reference suite', 'prologue': 'Public QA',
                        'dialogue_number': 2,
                        'problem_optimization': False, 'model_id': self.model, 'knowledge_id_list': [kb],
                        'model_params_setting': dict(PARAMS), 'knowledge_setting': search, 'model_setting': model_settings})
            app.data('PUT', app.path, {'desc': 'Metadata-only edit ' + VERSION})
            draft = app.data('GET', app.path)
            require(draft.get('model') == self.model and draft['knowledge_id_list'] == [kb]
                    and draft['desc'] == 'Metadata-only edit ' + VERSION, 'Partial edit detached resources')
            saved = app.publish()
            require(saved['type'] == 'SIMPLE' and saved['model'] == self.model and saved['knowledge_id_list'] == [kb]
                    and not saved['problem_optimization'] and saved['dialogue_number'] == 2
                    and saved['knowledge_setting'] == search and saved['model_params_setting'] == PARAMS
                    and saved['model_setting']['system'] == self.system and saved['model_setting']['prompt']
                    == model_settings['prompt'], 'Unconfirmed published settings')
            app.reader_login(sources=True)
            require(app.reader.get_adapter(app.origin).max_retries.total == 0, 'Do not retry generation')
            result[group] = {'app_id': app.app_id, 'kb': kb, 'model': self.model, 'metadata_preserved': True,
                             'top_n': SEARCH[group], 'similarity': 0.1, 'mode': 'blend', 'model_params': PARAMS}
        self.ready = True
        return {'version': VERSION, 'date_source_policy': self.date_source_policy, 'configured': result}

    @staticmethod
    def _ids(rows, kb, group):
        ids = [uuid_text(row['id']) for row in rows]
        require(len(set(ids)) == len(ids) <= SEARCH[group] and all(
            str(row['knowledge_id']) == kb and row['is_active'] and row['comprehensive_score'] > 0.1 for row in rows
        ), 'Unexpected retrieval ownership, status or threshold')
        return ids

    def _case(self, group, app, case, outcome):
        kb = self.kb[group]
        previous = app.results[-1]['chat_id'] if case.get('follow') else None
        hits = app.data('POST', f'/admin/api/workspace/default/knowledge/{kb}/hit_test',
                        {'query_text': case['query'], 'top_number': SEARCH[group],
                         'similarity': 0.1, 'search_mode': 'blend'})
        admin_ids = self._ids(hits, kb, group)
        outcome.update(admin_retrieved=len(hits), attempted=True)
        summary, row, answer = app.ask(case['query'], stream=case.get('stream', False), chat_id=previous,
                                       label=case['label'])
        outcome.update(summary)
        steps = {s.get('step_type'): s for s in row['execution_details']}
        search, model = steps['search_step'], steps['chat_step']
        require(model['model_id'] == self.model and search['problem_text'] == case['query'],
                'Wrong model or rewritten question')
        rows = row['paragraph_list']
        chat_ids = self._ids(rows, kb, group)
        scores = [p['comprehensive_score'] for p in rows]
        require(chat_ids == self._ids(search['paragraph_list'], kb, group), 'Stored search/source mismatch')
        messages = model['message_list']
        expected_history = []
        if previous:
            _, first_question, first_answer = app.turns[previous][0]
            expected_history = [{'role': 'user', 'content': first_question}, {'role': 'ai', 'content': first_answer}]
        has_context = bool(rows)
        sent = messages[-2]['content']
        dialogue_ok = (messages[1:-2] == expected_history and messages[0]['content'] == self.system
                       and messages[-2]['role'] == 'user' and (not has_context or sent.endswith(case['query']))
                       and messages[-1]['role'] == 'ai' and messages[-1]['content'] == answer)
        evidence = grade_sources(case, rows, sent)
        outcome.update(grade(case, answer), retrieved=len(rows), identical_ranked_ids=admin_ids == chat_ids,
                       same_hit_set=set(admin_ids) == set(chat_ids), ordered=scores == sorted(scores, reverse=True),
                       history_ok=dialogue_ok, history_turns=len(expected_history) // 2,
                       prompt_chars=len(sent), persisted_source_ids=chat_ids, admin_source_ids=admin_ids,
                       scores=[round(s, 6) for s in scores], support=evidence)
        outcome['date_source'] = dated_source(case, answer, rows, sent, hits) if date_only(case) else None
        valid = (dialogue_ok and outcome['facts'] and outcome['strict_json'] is not False
                 and outcome['identical_ranked_ids'] and outcome['ordered']
                 and all(item['in_prompt'] for item in evidence))
        # Preserve the old explicit-inline metric. Do not turn old runs into new passes.
        outcome['strict_inline_passed'] = valid and outcome['citations']
        outcome['passed'] = (valid and outcome['date_source'] if self.date_source_policy and date_only(case)
                             else outcome['strict_inline_passed'])

    def run(self, *, budget):
        require(self.ready and not self.started, 'Prepare one fresh suite')
        require(type(budget) is int and budget == sum(map(len, self.cases.values())) == 10, 'Budget must be ten')
        self.started = True
        try:
            for group, app in self.apps.items():
                for case in self.cases[group]:
                    outcome = {'group': group, 'label': case['label'], 'query': case['query'],
                               'expected': case['expected'], 'attempted': False, 'passed': False}
                    self.results.append(outcome)
                    try:
                        self._case(group, app, case, outcome)
                    except Exception as exc:
                        if app.results and app.results[-1]['label'] == case['label']:
                            outcome.update(app.results[-1])
                        outcome['error'] = str(exc) if isinstance(exc, CheckError) else type(exc).__name__
                        return self.report()
        finally:
            for app in self.apps.values():
                app.reader.close()
        return self.report()

    def report(self):
        return {'version': VERSION, 'date_source_policy': self.date_source_policy, 'apps': {k: v.app_id for k, v in self.apps.items()}, 'expected': 10,
                'metrics': {k: sum(r.get(k) is True for r in self.results)
                            for k in ('attempted', 'persisted', 'facts', 'citations', 'strict_json', 'same_hit_set',
                                      'identical_ranked_ids', 'ordered', 'history_ok', 'date_source',
                                      'strict_inline_passed', 'passed')},
                'cases': self.results}


def offline():
    for cases in manifest().values():
        for case in cases:
            urls = [url for _, _, url in case['evidence']]
            sample = ' '.join(case['expected'] + urls)
            if case.get('strict_json'):
                sample = json.dumps({'symbol': 'q', 'power': -30, 'sources': urls})
                require(grade(case, sample)['strict_json'], 'Valid JSON')
                fenced = grade(case, '~~~json\n' + sample + '\n~~~')
                require(fenced['facts'] and not fenced['strict_json'], 'Fenced JSON must fail strict parsing')
            result = grade(case, sample)
            require(result['facts'] and result['citations'], 'Correct public sample')
            require(not grade(case, 'not supported')['facts'], 'Incorrect sample')
            if urls:
                require(not grade(case, ' '.join(case['expected']))['citations'], 'Missing citation')
    print('OFFLINE PASS: 10 factual pairs, 9 source checks, strict JSON vs correct facts. No network.')


if __name__ == '__main__':
    offline()
