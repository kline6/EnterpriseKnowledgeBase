"""Operator-only disposable fixture: raw Top3 vs saved SIMPLE sources, no generator.

Requires the per-run system_admin synthetic account, local embedding model and
a newly created kline-ragqa-* container. This script creates its own six-document
KB and one reader application. The fixture owner removes the entire instance.
"""
import argparse
import json
from time import monotonic

from verify_live_system_data import Acceptance
from verify_public_rag import CORPUS, LOCAL_MODEL, Run, check, docker, emit, facts, uuid
from verify_rag_aliases import configure
from verify_rag_application import REFUSAL, links
from verify_rag_compound import CASES
from verify_rag_generation import manifest
from verify_rag_matrix import inputs
from verify_rag_workflow import App

POLICY = {'top_n': 3, 'similarity': .1, 'search_mode': 'blend', 'max_paragraph_char_number': 3000,
          'evidence_policy': 'anchored', 'no_references_setting': {'status': 'designated_answer', 'value': REFUSAL}}


def cases(negatives):
    for query, *targets in CASES:
        yield 'pair', query, [{'file': name, 'expected': [marker]} for name, _, marker in targets]
    for query in [
        '高效视频编码和 H.267 的批准日期分别是什么？', '吴哥窟和伦敦塔分别哪年列入世界遗产？',
        '好奇号是哪天发射的，着陆在哪个海洋？', '好奇号是哪天发射的，购入费用是多少？',
        'MER-A 和 MER-C 在火星上分别降落在哪里？', '高效视频编码和通用视频编码的批准日期分别是什么，门票价格是多少？',
    ]:
        yield 'partial', query, []
    for case in json.loads((CORPUS / 'alias-holdout.json').read_text('utf-8-sig')) + negatives:
        yield ('single' if case['expected'] else 'negative'), case['query'], ([case] if case['expected'] else [])
    public = manifest()
    for name, case in [('preceding', public['public'][0]), ('follow', public['public'][1]),
                       ('date', public['combined'][-1])]:
        yield name, case['query'], [{'file': file, 'expected': [marker]} for file, marker in case['support']]


def prepare(run, app):
    files, _, negatives = inputs()
    files['alias-holdout.md'] = (CORPUS / 'alias-holdout.md').read_bytes()
    kid = run.create('复合依据')
    docs = run.add(kid, files)
    run.assert_index(kid, docs)
    configure(run, kid, json.loads((CORPUS / 'compound-v1.json').read_text('utf-8-sig')))
    sources = {p['id']: (doc['id'], doc['name'], p['content']) for doc in docs for p in doc['paragraphs']}
    app.create({'type': 'SIMPLE', 'desc': 'Non-billable coverage check', 'prologue': 'Public QA',
                'dialogue_number': 2, 'model_id': None, 'knowledge_id_list': [kid], 'problem_optimization': False,
                'knowledge_setting': POLICY, 'model_setting': {'prompt': '{data}\n{question}',
                                                               'no_references_prompt': REFUSAL}})
    saved = app.publish()
    check(not saved['model'] and saved['knowledge_id_list'] == [kid] and saved['knowledge_setting'] == POLICY
          and saved['dialogue_number'] == 2 and not saved['problem_optimization'], 'Unexpected model or settings')
    app.reader_login(sources=True)
    emit('LOCAL_READY', {'kb': kid, 'app': app.app_id, 'generator': False})
    return kid, sources, list(cases(negatives))


def verify(run, app):
    started = monotonic()
    kid, sources, examples = prepare(run, app)
    counts, prior = {}, None
    totals = dict(raw=0, kept=0, passed=0, terminal=0, persisted=0)
    for i, (kind, query, expected) in enumerate(examples):
        hits = run.hit(kid, query, 'blend', 3, .1)
        check(hits and all(not {'alias_plan', 'alias_parts', 'alias_match', 'alias_query'}.intersection(h)
                           for h in hits), 'No raw candidates or internal plan escaped')
        stream = i % 2 == 0
        summary, saved, answer = app.ask(query, label=kind, stream=stream, chat_id=prior if kind == 'follow' else None)
        if kind == 'preceding':
            prior = summary['chat_id']
        steps = {s['step_type']: s for s in saved['execution_details']}
        trace = steps['search_step']['evidence_filter']
        rows = saved['paragraph_list']
        check(trace['policy'] == 'anchored' and trace['candidates'] == len(hits) and trace['kept'] == len(rows)
              and rows == steps['search_step']['paragraph_list'] and steps['chat_step']['model_id'] in (None, 'None')
              and saved['message_tokens'] == saved['answer_tokens'] == 0 and summary['persisted']
              and (not stream or summary['terminal']), 'Saved trace differs from application settings')
        prompt = steps['chat_step']['message_list'][-2]['content']
        if kind == 'follow':
            previous = app.turns[prior][0]
            messages = steps['chat_step']['message_list']
            check(summary['history_rows'] == 2 and messages[-4]['content'] == previous[1]
                  and messages[-3]['content'] == previous[2], 'Prior turn not retained')
        for item in rows:
            check(item['knowledge_id'] == kid and (uuid(item['document_id']), item['document_name'], item['content'])
                  == sources[uuid(item['id'])] and links(item['content'])
                  and f"<data>{item['title']}:{item['content']}</data>" in prompt
                  and any(item['id'] == hit['id'] and item['content'] == hit['content'] for hit in hits),
                  'Source/paragraph not in authorized KB, requested candidates, saved history or prompt')
        if not expected:
            ok = not rows and trace['decision'] == 'insufficient_evidence' and answer == REFUSAL and not links(answer)
        else:
            positions = trace.get('coverage', {}).get('source_positions', [1])
            ok = (len(rows) == len(expected) and sorted(positions) == list(range(1, len(expected) + 1))
                  and all(facts(case, rows[pos - 1]) for case, pos in zip(expected, positions))
                  and trace['decision'] == 'lexical_match' and answer != REFUSAL
                  and (kind != 'pair' or trace['coverage']['state'] == 'complete'))
        totals['passed'] += int(ok)
        totals['raw'] += len(hits)
        totals['kept'] += len(rows)
        totals['terminal'] += int(stream and summary['terminal'])
        totals['persisted'] += int(summary['persisted'])
        counts[kind] = counts.get(kind, 0) + int(ok)
        emit('RESULT', dict(index=i, kind=kind, matched=trace.get('coverage', {}).get('matched'),
                            kept=len(rows), passed=ok))
    emit('TOTALS', dict(totals, by_kind=counts, duration_s=round(monotonic() - started, 2)))
    check(not run.issues and totals['passed'] == len(examples) == 29, 'Review failed cases, no automatic retry')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--container', required=True)
    parser.add_argument('--id', required=True)
    parser.add_argument('--port', required=True, type=int)
    args = parser.parse_args()
    args.model = LOCAL_MODEL
    run = Run(args)
    run.session.close()
    actor = json.loads(docker('exec', run.cid, 'cat', '/run/qa-only/system_admin.json'))
    with Acceptance(args.port).signed_in(actor['username'], actor['password']) as admin:
        run.session = admin.session
        app = App(admin.session, f'http://127.0.0.1:{args.port}', 'compound')
        try:
            verify(run, app)
        finally:
            app.reader.close()


if __name__ == '__main__':
    main()
