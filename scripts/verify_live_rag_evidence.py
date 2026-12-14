"""One explicitly authorized local-only SIMPLE app, no generation provider or call.

Use only the disposable docker fixture and its synthetic database identity after
verify_rag_aliases.py has finished its five-file core corpus. No KB mutation.
This is a retrieval, structured source, and fallback test, not a generation run.
"""
import argparse
import json
import re

from verify_public_rag import CORPUS, LOCAL_MODEL, PATH, Run, check, emit, facts, uuid
from verify_rag_application import REFUSAL, links
from verify_rag_generation import date_only, manifest
from verify_rag_matrix import inputs
from verify_rag_workflow import App


def verify(run, app, kid):
    files, positives, negatives = inputs()
    snapshot = run.api('GET', PATH + '/' + kid)
    aliases = json.loads((CORPUS / 'aliases-v1.json').read_text('utf-8-sig'))
    check(re.fullmatch(r'Kline RAG · 别名对照 [0-9a-f]{8}', snapshot['name'])
          and snapshot['desc'] == 'NASA / NIST public facts, isolated QA'
          and snapshot['embedding_model_id'] == LOCAL_MODEL
          and snapshot['meta'].get('retrieval_aliases_v1') == aliases['retrieval_aliases_v1'],
          'Expected the alias-enabled public core fixture with the local embedding model')
    search = {'search_mode': 'blend', 'top_n': 3, 'similarity': 0.1, 'max_paragraph_char_number': 3000,
              'evidence_policy': 'anchored',
              'no_references_setting': {'status': 'designated_answer', 'value': REFUSAL}}
    # Deliberately omit optional prologue to exercise the non-null default.
    app.create({'type': 'SIMPLE', 'desc': 'Public evidence only; no generator', 'dialogue_number': 0,
                'model_id': None, 'knowledge_id_list': [kid], 'problem_optimization': False,
                'knowledge_setting': search, 'model_setting': {'prompt': '{data}\n{question}',
                                                            'no_references_prompt': REFUSAL}})
    saved = app.publish()
    check(not saved['model'] and saved['knowledge_id_list'] == [kid] and saved['prologue'] == ''
          and saved['knowledge_setting'] == search and not saved['problem_optimization'], 'Published config mismatch')
    app.reader_login(sources=True)
    emit('PUBLISHED', dict(id=app.app_id, omitted_prologue=True, generator=False, policy=search['evidence_policy']))
    totals = {'negatives': 0, 'positives': 0, 'dates': 0, 'terminal': 0, 'retained': 0, 'raw': 0, 'passed': 0}
    dates = [dict(query=c['query'], expected=c['expected'], file=c['support'][0][0], kind='date_only')
             for group in manifest().values() for c in group if date_only(c)]
    # Negative and cross-language examples first. No retries, one session per question.
    cases = negatives + [positives[3]] + dates + positives[:3] + positives[4:]
    for i, case in enumerate(cases):
        stream = i % 2 == 1
        query = case['query']
        hits = run.api('POST', f'{PATH}/{kid}/hit_test', json={
            'query_text': query, 'top_number': 3, 'similarity': 0.1, 'search_mode': 'blend'})
        check(0 < len(hits) <= 3 and all(h['knowledge_id'] == kid and h['is_active'] and
              h['document_name'] in files for h in hits), 'Unexpected candidate scope')
        summary, row, answer = app.ask(query, stream=stream, label=str(i))
        steps = {s['step_type']: s for s in row['execution_details']}
        report = steps['search_step']['evidence_filter']
        rows = row['paragraph_list']
        check(report['policy'] == 'anchored' and report['candidates'] == len(hits)
              and report['kept'] == len(rows) and steps['search_step']['paragraph_list'] == rows
              and steps['chat_step']['model_id'] in (None, 'None') and row['message_tokens'] == 0
              and row['answer_tokens'] == 0 and summary['persisted'] and (not stream or summary['terminal']),
              'Inconsistent saved trace')
        prompt = steps['chat_step']['message_list'][-2]['content']
        if case['kind'] == 'negative':
            ok = (answer == REFUSAL and not rows and not links(answer)
                  and report['decision'] == 'insufficient_evidence')
            totals['negatives'] += int(ok)
        else:
            # Only credit retained structured evidence, NOT the model-unconfigured response.
            supported = [item for item in rows if facts(case, item) and item['knowledge_id'] == kid
                         and len(links(item['content'])) == 1
                         and f"<data>{item['title']}:{item['content']}</data>" in prompt
                         and any(uuid(hit['id']) == uuid(item['id'])
                                 and uuid(hit['document_id']) == uuid(item['document_id'])
                                 and hit['content'] == item['content'] for hit in hits)]
            ok = bool(supported and len(supported) == len(rows) and report['decision'] == 'lexical_match'
                      and answer != REFUSAL)
            totals['dates' if case['kind'] == 'date_only' else 'positives'] += int(ok)
        totals['raw'] += len(hits)
        totals['retained'] += len(rows)
        totals['terminal'] += int(stream and summary['terminal'])
        totals['passed'] += int(ok)
        emit('EVIDENCE', dict(index=i, kind=case['kind'], raw=len(hits), kept=len(rows),
                              stream=stream, passed=ok))
    emit('TOTALS', totals)
    check(totals['passed'] == len(cases) == 19, 'Evidence matrix mismatch; inspect failing indices')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--container', required=True)
    parser.add_argument('--id', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--core', required=True)
    args = parser.parse_args()
    args.model = LOCAL_MODEL
    run = Run(args)
    run.login()
    app = App(run.session, f'http://127.0.0.1:{args.port}', 'evidence')
    try:
        verify(run, app, uuid(args.core))
    finally:
        app.reader.close()
        run.session.close()


if __name__ == '__main__':
    main()
