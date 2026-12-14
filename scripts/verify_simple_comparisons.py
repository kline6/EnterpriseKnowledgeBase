"""Operator-only comparison benchmark. No provider URLs, keys or inference by default.

Run without arguments for local grader checks. --container/--id/--port means
a NEW QA corpus and published SIMPLE app, *no* generator. For an explicitly
approved, preconfigured model, call compare(run, origin, model_id=..., budget=8)
using the disposable Run's own authenticated session. No direct provider calls,
downloads, automatic retries or broad changes to existing objects.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

if __package__:
    from .verify_public_rag import LOCAL_MODEL, Run, check, docker, emit, sections, uuid
    from .verify_rag_application import REFUSAL, URL, links, normalized
    from .verify_rag_workflow import App
else:
    from verify_public_rag import LOCAL_MODEL, Run, check, docker, emit, sections, uuid
    from verify_rag_application import REFUSAL, URL, links, normalized
    from verify_rag_workflow import App


FILE = 'heritage-comparison.md'
RAW = (Path(__file__).resolve().parent / 'fixtures/rag-public' / FILE).read_bytes()
check(hashlib.sha256(RAW.replace(b'\r\n', b'\n')).hexdigest()
      == 'e32320e6158a58f25e6be6189902a9201e5d4581ec46a506a31fd98570efc7e9', 'Review fixture before use')
DOCS = dict(sections(RAW))
SYSTEM = ('只依据本轮资料回答，不推测；上轮缺资料不代表本轮也缺。'
          '两项都能确定时，按照问题顺序逐项列出，每项单独一行，格式：地点名称 属性 数值 原始网址。'
          '属性应明确写“注册年份”或“条目编号”，数值只写阿拉伯数字。每行逐字复制该地点的完整 HTTPS 链接。'
          '不可加编号、无关数值或附注。任一项缺依据时只回复“资料不足。”')
PROMPT = '资料：\n{data}\n问题：{question}'
POLICY = {'top_n': 3, 'similarity': .1, 'search_mode': 'blend', 'max_paragraph_char_number': 3000,
          'evidence_policy': 'anchored', 'no_references_setting': {'status': 'designated_answer', 'value': REFUSAL}}
YEAR, CODE = '注册年份', '条目编号'
CASES = [
    ('partial', '请比较泰山与莫高窟的注册年份，分别给出数值。', []),
    ('corrected', '请比较泰山与丽江古城的注册年份，分别给出数值。', [('泰山', YEAR, '1987'), ('丽江古城', YEAR, '1997')]),
    ('two-sites', '大足石刻与黄山的条目编号分别是多少？', [('大足石刻', CODE, '912'), ('黄山', CODE, '547')]),
    ('both-fields', '天坛的注册年份和条目编号分别是多少？', [('天坛', YEAR, '1998'), ('天坛', CODE, '881')]),
    ('two-conditions', '黄龙风景名胜区的注册年份是哪年，庐山国家公园的条目编号是多少？',
     [('黄龙风景名胜区', YEAR, '1992'), ('庐山国家公园', CODE, '778')]),
    ('reversed', '请比较丽江古城与泰山的条目编号，分别给出数值。', [('丽江古城', CODE, '811'), ('泰山', CODE, '437')]),
    ('unknown', '长城与莫高窟的条目编号分别是多少？', []),
    ('extra', '请比较泰山与丽江古城的注册年份，分别给出数值，门票价格是多少？', []),
]


def reference(name):
    urls = links(DOCS[name])
    check(len(urls) == 1 and next(iter(urls)).startswith('https://whc.unesco.org/zh/list/'), 'Bad original URL')
    return next(iter(urls))


def grade(targets, answer):
    """No numbers hidden in URLs. Require exact subject-value pairing and source association."""
    if not targets:
        ok = answer == REFUSAL
        return dict(facts=ok, links=not links(answer), attributed=ok)
    expected_urls = {reference(n) for n, _, _ in targets}
    rows = [line for line in answer.splitlines() if line.strip()]
    correct = mapped = len(rows) == len(targets)
    for (name, field, value), line in zip(targets, rows):
        visible = normalized(line)
        correct &= (name in visible and field in visible and re.findall(r'\d+', visible) == [value]
                    and not any(elsewhere in visible for elsewhere in DOCS if elsewhere != name)
                    and not any(term in visible for term in (YEAR, CODE) if term != field))
        mapped &= (links(line) == {reference(name)} and len(URL.findall(line)) == 1)
    return dict(facts=correct, links=links(answer) == expected_urls, attributed=bool(correct and mapped))


def expected_messages(index, rows):
    """Only checked-in paragraphs, reviewed questions and a real refusal may be replayed."""
    blocks = []
    for r in rows:
        title, body = r['title'], r['content']
        check(title.strip() in DOCS and body.strip() == DOCS[title.strip()], 'Unexpected material')
        blocks.append(f'<data>{title}:{body}</data>')
    question = CASES[index][1]
    messages = [{'role': 'system', 'content': SYSTEM}]
    if index == 1:
        messages += [{'role': 'user', 'content': CASES[0][1]}, {'role': 'ai', 'content': REFUSAL}]
    user = PROMPT.format(data='\n'.join(blocks), question=question) if blocks else REFUSAL
    messages.append({'role': 'user', 'content': user})
    return messages


def fingerprint(messages):
    wire = json.dumps(messages, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(wire).hexdigest()


def checkpoint(index, rows, messages):
    # Store only section order, whitespace framing and a hash. Recover the
    # exact prompt from the checked-in corpus, never from a free-text file.
    framing = []
    for row in rows:
        title = row['title'].strip()
        entry = {'name': title}
        for key in ('title', 'content'):
            value = row[key]
            entry[key] = [value[:len(value) - len(value.lstrip())], value[len(value.rstrip()):]]
        framing.append(entry)
    capsule = dict(index=index, framing=framing, messages_sha256=fingerprint(messages))
    check(restore(capsule) == messages, 'Replay would change the prompt')
    return capsule


def restore(capsule):
    index = capsule['index']
    check(type(index) is int and 0 <= index < len(CASES) and CASES[index][2], 'No generator on refused input')
    rows = []
    for part in capsule['framing']:
        name = part['name']
        row = {}
        for key, core in [('title', name), ('content', DOCS[name])]:
            before, after = part[key]
            check(all(not s.strip() and len(s) < 64 for s in (before, after)), 'Unexpected formatting')
            row[key] = before + core + after
        rows.append(row)
    names = [r['title'].strip() for r in rows]
    check(sorted(names) == sorted({target[0] for target in CASES[index][2]}), 'Unmatched replay source')
    messages = expected_messages(index, rows)
    check(fingerprint(messages) == capsule['messages_sha256'], 'Stored message digest mismatch')
    return messages


def selfcheck():
    check(len(CASES) == 8 and len(DOCS) == 8, 'Unexpected fixture size')
    for i, (_, _, targets) in enumerate(CASES):
        if not targets:
            check(grade([], REFUSAL)['attributed'] and not grade([], REFUSAL + '。')['attributed'], 'Refusal')
            continue
        check(all(f'{field}为 {value}' in DOCS[name] for name, field, value in targets), 'Mislabeled public fact')
        lines = [f'{name} {field} {value} {reference(name)}' for name, field, value in targets]
        answer = '\n'.join(lines)
        check(all(grade(targets, answer).values()), 'True example')
        check(not grade(targets, lines[0])['facts'], 'Half answer')
        check(not grade(targets, '\n'.join(lines[::-1]))['facts'], 'Reversed facts')
        check(not grade(targets, answer.replace(targets[0][2], '', 1))['facts'], 'URL-only number')
        check(not grade(targets, answer.replace(reference(targets[0][0]), 'https://example.invalid/'))['links'],
              'Unsupported source')
        if targets[0][0] != targets[1][0]:
            switched = '\n'.join(line.rsplit(' ', 1)[0] + ' ' + reference(other[0])
                                 for line, other in zip(lines, targets[::-1]))
            check(grade(targets, switched)['links'] and not grade(targets, switched)['attributed'], 'Swapped sources')
        fixture = [{'title': t, 'content': DOCS[t] + '\n'} for t in dict.fromkeys(name for name, _, _ in targets)]
        messages = expected_messages(i, fixture)
        check(restore(checkpoint(i, fixture, messages)) == messages and messages[-1]['role'] == 'user', 'Replay')
    emit('OFFLINE', {'fixtures': len(CASES), 'model_calls': 0})


def assess_step(index, actual, answer, hits, sources, kid, model):
    label, question, targets = CASES[index]
    steps = {s['step_type']: s for s in actual['execution_details']}
    saved = steps['search_step']
    trace, chat = saved['evidence_filter'], steps['chat_step']
    retained = actual['paragraph_list']
    check(trace['policy'] == 'anchored' and trace['candidates'] == len(hits)
          and trace['kept'] == len(retained) and retained == saved['paragraph_list']
          and saved['problem_text'] == question and str(chat['model_id']) == str(model), 'Unexpected saved execution')
    source_order = []
    for row in retained:
        check(row['knowledge_id'] == kid and (row['document_id'], row['title'], row['content']) == sources[row['id']]
              and row['document_name'] == FILE and row['is_active']
              and row.get('hit_handling_method') != 'directly_return', 'Source mismatch')
        source_order.append(next(i for i, h in enumerate(hits, 1)
                                 if h['id'] == row['id'] and h['content'] == row['content']))
    check(sorted(set(source_order)) == source_order, 'Modified candidate order')
    messages = expected_messages(index, retained)
    check(chat['message_list'] == [*messages, {'role': 'ai', 'content': answer}], 'Prompt or history altered')
    coverage = trace.get('coverage', {})
    positions = coverage.get('source_positions', [])
    tokens = [actual['message_tokens'], actual['answer_tokens']]
    result = dict(label=label, candidates=len(hits), source_ranks=source_order, positions=positions, tokens=tokens)
    if targets:
        supported = (trace['decision'] == 'lexical_match' and coverage.get('state') == 'complete'
                     and len(positions) == len(targets) and set(positions) == set(range(1, len(retained) + 1))
                     and all(retained[n - 1]['title'].strip() == name
                             and f'{field}为 {value}' in retained[n - 1]['content']
                             and links(retained[n - 1]['content']) == {reference(name)}
                             for (name, field, value), n in zip(targets, positions)))
        result.update(evidence=supported)
        if model:
            quality = grade(targets, answer)
            result.update(quality, passed=supported and all(quality.values()))
            if (len(answer) < 500 and links(answer) <= {reference(n) for n in DOCS}
                    and not re.search(r'[A-Za-z0-9_-]{16,}', URL.sub(' ', answer))):
                result['answer'] = answer
        else:
            check(tokens == [0, 0], 'Unexpected generation')
            result['passed'] = supported
    else:
        refused = (not retained and answer == REFUSAL and tokens == [0, 0]
                   and trace['decision'] in ('insufficient_evidence', 'no_candidates'))
        result.update(refused=refused, passed=refused)
    return result, messages


def compare(run, origin, *, model_id=None, budget, guard=None):
    check(type(budget) is int and budget == len(CASES) == 8 and not run.created, 'One fresh eight-turn QA run')
    check(origin + '/admin/api/' == run.url, 'Expected pinned origin')
    if model_id:
        model_id = uuid(model_id)
        check(callable(guard), 'Active model guard required')
    kid = run.create('公开双项')
    docs = run.add(kid, {FILE: RAW})
    run.assert_index(kid, docs)
    sources = {p['id']: (d['id'], p['title'], p['content']) for d in docs for p in d['paragraphs']}
    path = run.path(kid, '').rstrip('/')
    check(not run.api('GET', path)['meta'], 'Fresh comparison KB required')
    options = {'retrieval_compound_v1': True}
    run.api('PUT', path, json={'meta': options})
    check(run.api('GET', path)['meta'] == options, 'KB options mismatch')
    app = App(run.session, origin, 'public-pairs')
    results, capture = [], []
    try:
        app.create({'type': 'SIMPLE', 'desc': 'Isolated comparison', 'prologue': 'Public QA',
                    'dialogue_number': 2, 'problem_optimization': False, 'knowledge_id_list': [kid],
                    'knowledge_setting': POLICY, 'model_id': model_id,
                    'model_setting': {'system': SYSTEM, 'prompt': PROMPT, 'no_references_prompt': REFUSAL,
                                      'reasoning_content_enable': False}})
        saved = app.publish()
        check(saved['type'] == 'SIMPLE' and (saved['model'] or None) == model_id and saved['knowledge_id_list'] == [kid]
              and saved['knowledge_setting'] == POLICY and saved['dialogue_number'] == 2
              and saved['model_setting']['system'] == SYSTEM and saved['model_setting']['prompt'] == PROMPT
              and not saved['problem_optimization'], 'Published settings mismatch')
        app.reader_login(sources=True)
        check(app.reader.get_adapter(origin).max_retries.total == 0, 'Do not retry')
        emit('READY', {'turns': budget, 'generator_bound': model_id is not None})
        prior = None
        for index, (label, query, targets) in enumerate(CASES):
            hits = run.hit(kid, query, 'blend', 3, .1)
            check(not run.issues and all(h['id'] in sources for h in hits), 'Unexpected retrieval scope/order')
            if model_id:
                guard()
            stream = bool(index % 2)
            summary, actual, answer = app.ask(query, stream=stream, chat_id=prior if index == 1 else None, label=label)
            if not index:
                prior = summary['chat_id']
            check(summary['persisted'] and summary['history_rows'] == (2 if index == 1 else 1)
                  and (not stream or summary['terminal']), 'Wire or persistence failure')
            outcome, messages = assess_step(index, actual, answer, hits, sources, kid, model_id)
            outcome.update(stream=stream, elapsed_ms=summary['response_ms'])
            results.append(outcome)
            emit('TURN', outcome)
            if not targets:
                check(outcome['refused'], 'Negative request was not rejected; stop')
            elif not model_id and outcome['evidence']:
                capture.append(checkpoint(index, actual['paragraph_list'], messages))
        report = dict(mode='live' if model_id else 'evidence_only', turns=len(results),
                      raw=sum(r['candidates'] for r in results), kept=sum(len(r['source_ranks']) for r in results),
                      terminal=sum(r['stream'] for r in results), history=True,
                      **{key: sum(r.get(key) is True for r in results)
                         for key in ('refused', 'evidence', 'facts', 'links', 'attributed', 'passed')})
        emit('TOTAL', report)
        return report, capture
    finally:
        app.reader.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--container')
    parser.add_argument('--id')
    parser.add_argument('--port', type=int)
    args = parser.parse_args()
    selfcheck()
    if all(v is None for v in vars(args).values()):
        return
    check(args.container and args.id and args.port, 'All three pins required')
    if __package__:
        from .verify_live_system_data import Acceptance
    else:
        from verify_live_system_data import Acceptance
    args.model = LOCAL_MODEL
    run = Run(args)
    run.session.close()
    actor = json.loads(docker('exec', run.cid, 'cat', '/run/qa-only/system_admin.json'))
    with Acceptance(args.port).signed_in(actor['username'], actor['password']) as admin:
        run.session = admin.session
        stats, public_prompts = compare(run, f'http://127.0.0.1:{args.port}', budget=8)
        emit('PUBLIC_HASHES', public_prompts)
        check(stats['passed'] == 8, 'One or more comparisons failed')


if __name__ == '__main__':
    main()
