"""SIMPLE evidence policy tests. No network, app instance, model or live DB."""
import ast
import json
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'apps'))
sys.path.insert(0, str(ROOT / 'scripts'))

from application.chat_pipeline.evidence import anchored_rows
from application.test_search_paragraph_order import load_search
from application.test_simple_streaming import load_step
from knowledge.vector.retrieval_aliases import match_alias, select_hits
from verify_public_rag import facts, sections
from verify_rag_generation import dated_source, grade, manifest
from verify_rag_matrix import inputs

RULES = json.loads((ROOT / 'scripts/fixtures/rag-public/aliases-v1.json').read_text('utf-8-sig'))['retrieval_aliases_v1']


def row(title, content, n=1):
    return {'title': title, 'content': content, 'id': str(UUID(int=n)), 'knowledge_id': str(UUID(int=80)),
            'document_id': str(UUID(int=100 + n)), 'hit_handling_method': 'optimization'}


def fixtures():
    files, positive, negative = inputs()
    rows = []
    for name, raw in files.items():
        for title, content in sections(raw):
            rows.append(dict(row(title, content, len(rows) + 1), document_name=name))
    return rows, positive, negative


class EvidenceTests(unittest.TestCase):
    @staticmethod
    def single_blend(query, item, rules, budget=2000):
        plan = match_alias(query, rules, include_canonical=True)
        pid = item['id']
        candidates = [{'paragraph_id': pid, 'comprehensive_score': .54}]
        source = {pid: ('owned', item['title'], item['content'])}
        hits = select_hits(candidates, {pid: ('owned', plan)} if plan else {}, source, 1,
                           blend_candidates=candidates)
        return anchored_rows(query, [item], hits, budget)

    def test_full_english_calendar_dates_preserve_public_source_text(self):
        cases = (
            ('Voyager 2', 'interstellar space', 'When did Voyager 2 reach interstellar space?',
             'Voyager 2 reached interstellar space on November 5, 2018.'),
            ('H.265', 'approval', 'What is the H.265 approval date?',
             'The approval date of H.265 was 29 April 2015.'),
            ('H.266', 'approval', 'When was H.266 first approved?',
             'The first edition of H.266 has the approval date August 29, 2020.'),
            ('Perseverance', 'launched', 'When was Perseverance launched?',
             'Perseverance launched on 30 July 2020.'),
            ('Curiosity', 'launched', 'When was Curiosity launched?',
             'Curiosity launched on November 26, 2011.'),
        )
        for entity, topic, query, content in cases:
            with self.subTest(query=query):
                item = row('Mission or standard chronology', content)
                rules = [{'entity': [entity], 'topic': [topic, 'approved'] if topic == 'approval' else [topic]}]
                self.assertEqual(self.single_blend(query, item, rules), [item])

    def test_english_calendar_dates_do_not_relax_event_or_calendar_checks(self):
        query = 'When did Voyager 2 reach interstellar space?'
        rules = [{'entity': ['Voyager 2'], 'topic': ['interstellar space']}]
        clauses = (
            'Voyager 2 reached interstellar space on February 29, 2019.',
            'Voyager 2 reached interstellar space on 31 April 2018.',
            'Voyager 2 reached interstellar space on November 5, 2018-11.',
            'Voyager 2 was scheduled to reach interstellar space on November 5, 2018.',
            'Voyager 2 reached interstellar space, and a report was published on November 5, 2018.',
            'Voyager 2 launched on November 5, 2018 and later reached interstellar space.',
            'Voyager 3 reached interstellar space on November 5, 2018. Voyager 2 was nearby.',
            'Voyager 2 reached interstellar space on November 5, 2018 or November 6, 2018.',
            'Voyager 2 reached interstellar space on an unknown date, see https://example.invalid/2018-11-05.',
        )
        for content in clauses:
            with self.subTest(content=content):
                self.assertEqual(self.single_blend(query, row('Timeline', content), rules), [])

    def test_strict_blend_checks_the_date_before_consuming_top_one(self):
        from application.chat_pipeline.evidence import alias_date_verifier

        query = 'What is the H.265 approval date?'
        rules = [{'entity': ['H.265'], 'topic': ['approval']}]
        plan = match_alias(query, rules, include_canonical=True)
        no_date = row('H.265 approval', 'H.265 approval archive does not include the date.')
        correct = row('H.265 approval', 'The approval date of H.265 was 29 April 2015.', 2)
        ranked = [{'paragraph_id': no_date['id'], 'comprehensive_score': .78},
                  {'paragraph_id': correct['id'], 'comprehensive_score': .65}]
        owners = {r['id']: ('trusted', plan) for r in [no_date, correct]}
        sources = {r['id']: ('trusted', r['title'], r['content']) for r in [no_date, correct]}

        def choose(rows, verifier=None):
            return select_hits(rows, owners, sources, 1, blend_candidates=rows, verify_blend_alias=verifier)

        standard = choose(ranked)
        self.assertEqual(standard[0]['paragraph_id'], no_date['id'])
        self.assertEqual(anchored_rows(query, [no_date], standard, 200), [])
        strict = choose(ranked, alias_date_verifier(200))
        self.assertEqual(strict[0]['paragraph_id'], correct['id'])
        self.assertEqual(strict[0]['comprehensive_score'], .65)
        self.assertEqual(anchored_rows(query, [correct], strict, 200), [correct])
        self.assertEqual(choose(ranked[:1], alias_date_verifier(200)), [])
        self.assertEqual(choose(ranked, alias_date_verifier(22)), [])

    def test_blend_parallel_event_rechecks_visible_title_and_date_link(self):
        rules = [{'entity': ['Relay 7', '中继七号'], 'topic': ['polar orbit', '极地轨道']}]
        title = 'Relay arrival in polar orbit'
        body = ('Both probes reached polar orbit in different years. '
                'The entry date for Relay 6 was 2020-01-02. For Relay 7 it was 2021-03-04.')
        questions = ('When did Relay 7 reach polar orbit?', '中继七号何时进入极地轨道？',
                     'Relay 7 是何时进入 polar orbit 的？')
        for query in questions:
            for item in (row(title, body), row('', title + '\n\n' + body)):
                self.assertEqual(self.single_blend(query, item, rules), [item], query)
                self.assertFalse(self.single_blend(query, item, rules, len(title + body) - 8))
            for bad in (row('Unrelated heading', body), row(title, body.replace('reached', 'never reached')),
                        row(title, body.replace('entry date', 'launch date')),
                        row(title, body.replace('Relay 6', 'Other 6')),
                        row(title, body.replace('Relay 7', 'Relay 70')),
                        row(title, body.replace('it was', 'launched on')),
                        row(title, body + ' For Relay 7 it was 2022-04-05.'),
                        row(title, 'Relay 7 launched on 2021-03-04. Relay 6 reached polar orbit later.')):
                self.assertFalse(self.single_blend(query, bad, rules), (query, bad['content']))
        for query in ('中继七号何时离开极地轨道？', '中继七号进入极地轨道的费用是多少？',
                      'When did Relay 7 leave polar orbit?'):
            self.assertFalse(self.single_blend(query, row(title, body), rules), query)
        for event in ('Relay 7 launched on 2021-03-04 and later reached polar orbit.',
                      'Relay 7 reached polar orbit after a launch on 2021-03-04.',
                      'Relay 7 was expected to reach polar orbit on 2021-03-04.',
                      'Relay 7 reached polar orbit in a simulation on 2021-03-04.'):
            self.assertFalse(self.single_blend(questions[0], row(title, event), rules), event)

    def test_blend_dates_need_the_requested_event_and_visible_subject(self):
        rules = [{'entity': ['Station 8', '八号站'], 'topic': ['activation', '启用']}]
        query = '八号站何时启用？'
        direct = row('Lifecycle', 'Station 8 activation was on 2021-03-04.')
        self.assertEqual(self.single_blend(query, direct, rules), [direct])
        for content in ('Station 8 activation pending. Construction began 2021-03-04.',
                        'Station 8 failed on 2021-03-04. Station 9 activation was on 2021-04-05.',
                        'Station 8 activation was not on 2021-03-04.',
                        'Station 8 activation was on 2021-03-04 or 2021-03-05.'):
            self.assertFalse(self.single_blend(query, row('Lifecycle', content), rules), content)

    def test_only_a_bare_labelled_date_can_follow_the_event_clause(self):
        rules = [{'entity': ['Relay 7'], 'topic': ['启用', 'activated']}]
        query = 'When was Relay 7 activated?'
        valid = row('Timeline', '首次启用的是中继七号（Relay 7），日期为 2021-01-02。')
        self.assertEqual(self.single_blend(query, valid, rules), [valid])
        for label in ('审查日期为', '随后维护日期为', '中继五号日期为'):
            other = dict(valid, content=valid['content'].replace('日期为', label))
            self.assertFalse(self.single_blend(query, other, rules), label)

    def test_english_preposition_is_not_part_of_a_dotted_identifier(self):
        rules = [{'entity': ['X.420'], 'topic': ['approval', 'approved']}]
        source = row('Standard', 'The first edition of X.420 has the approval date 2022-02-01.')
        for query in ('When was X.420 first approved?', 'What is the X.420 approval date?',
                      'What is the approval date for X.420?'):
            self.assertEqual(self.single_blend(query, source, rules), [source], query)
            for bad in ('X.420.1', 'X.4200', 'X.42'):
                self.assertFalse(self.single_blend(query.replace('X.420', bad), source, rules), bad)
        later = dict(source, content=source['content'].replace('first', 'second'))
        self.assertFalse(self.single_blend('When was X.420 first approved?', later, rules))

    def test_public_positives_and_hard_negatives_given_every_paragraph(self):
        # Not a retrieval benchmark. Exhaust all 14 raw candidate rows before checking facts.
        rows, positives, negatives = fixtures()
        self.assertEqual(len(rows), 14)
        for case in positives + negatives:
            with self.subTest(question=case['query']):
                result = anchored_rows(case['query'], rows, [], 5000)
                if case in negatives or case['file'] == 'voyager-interstellar.md' and case['kind'] == 'cjk':
                    self.assertEqual(result, [])
                else:
                    self.assertTrue(result)
                    self.assertTrue(all(facts(case, record) for record in result))

    def test_verified_alias_supplies_only_local_spelling_not_unmentioned_attribute(self):
        rows, positive, _ = fixtures()
        case = positive[3]
        original = next(record for record in rows if facts(case, record))
        pid = original['id']
        source = {pid: ('owned', original['title'], original['content'])}
        for question, expected in [(case['query'], [original]), ('旅行者二号进入星际空间的费用是多少？', [])]:
            plan = match_alias(question, RULES)
            self.assertIsNotNone(plan)
            hits = select_hits([{'paragraph_id': pid}], {pid: ('owned', plan)}, source, 3)
            self.assertTrue(hits[0]['alias_match'])
            self.assertEqual(anchored_rows(question, rows, hits, 3000), expected)

    def test_neighbouring_codes_and_wrong_events(self):
        rows = [row('Batch NX-41', 'NX-41 was delivered on 2023-07-16. The team discussed retirement.'),
                row('试验', 'NX-41 于 2023-07-16 完成试验。', 2), row('验收', '编号 D-4 于 2024-07-16 验收。', 3)]
        for question in ('When was NX-42 delivered?', 'What is the retirement date of NX-41?',
                         'NX-41 的退役日期是几号？', 'NX-41 的采购费用是多少？', '编号 D-8 哪天验收？'):
            self.assertFalse(anchored_rows(question, rows, [], 3000), question)
        for index, question in enumerate(('When was NX-41 delivered?', 'NX-41 哪天完成试验？', '编号 D-4 哪天验收？')):
            self.assertEqual(anchored_rows(question, rows, [], 3000), [rows[index]], question)

    def test_held_out_catalog_and_warehouse(self):
        rows = [row('货物入库', '2024-10-09 完成 ZX-820 货物入库。'),
                row('Assembly', 'The AX-93 crane was inspected on 2025-06-11. HX-20 is being assembled.', 2)]
        for question in ('ZX-82 货物入库日期？', 'What is the fuel cost for AX-93?',
                         'When was HX-20 inspected?', 'ZX-820 货物型号的保修期是多少？'):
            self.assertFalse(anchored_rows(question, rows, [], 3000), question)
        self.assertEqual(anchored_rows('ZX-820 货物入库日期？', rows, [], 3000), rows[:1])
        self.assertEqual(anchored_rows('When was AX-93 inspected?', rows, [], 3000), rows[1:])

    def test_statistical_year_is_not_a_subject(self):
        july = row(
            '2025年夏粮产量数据公告 2025-07-10',
            '2025年全国夏粮总产量14973.8万吨，每公顷产5633.8公斤。',
            7,
        )
        december = row(
            '2025年粮食产量数据公告 2025-12-12',
            '2025年全国夏粮总产量14974.6万吨，每公顷产5634.1公斤。',
            8,
        )
        older = row(
            '2024年各地区夏粮产量情况',
            '2024年全国夏粮总产量14977.9万吨，每公顷产5628.0公斤。',
            9,
        )
        candidates = [july, older, december]
        for crop in ('咖啡豆', '可可豆'):
            with self.subTest(crop=crop):
                self.assertEqual(
                    anchored_rows(f'2025年全国{crop}总产量是多少万吨？', candidates, [], 5000),
                    [],
                )
        self.assertEqual(
            anchored_rows('2025年全国夏粮总产量是多少万吨？', candidates, [], 5000),
            [july, december],
        )

    def test_order_budget_and_source_only(self):
        query = 'When was NX-41 delivered?'
        statement = 'NX-41 was delivered on 2023-07-16.'
        rows = [row('', 'Read https://example.invalid/NX-41/delivered/2023-07-16'),
                row('A', statement + ' more text', 2), row('B', statement, 3)]
        self.assertEqual(anchored_rows(query, rows, [], 1000), rows[1:])
        self.assertEqual(anchored_rows(query, rows, [], 20), [])
        self.assertEqual(anchored_rows(query, rows, [], len(statement) + 2), [dict(rows[1], content=statement)])
        self.assertTrue(rows[1]['content'].endswith('more text'))
        self.assertFalse(anchored_rows(query, [dict(rows[1], hit_handling_method='directly_return')],
                                       [], len(statement) + 2))

    def test_multihop_is_not_claimed_from_one_passage(self):
        rows, _, _ = fixtures()
        cases = [case for group in manifest().values() for case in group]
        for case in cases:
            selected = anchored_rows(case['query'], rows, [], 5000)
            if case['label'] in ('two-hop', 'unsupported'):
                self.assertFalse(selected)
            else:
                self.assertTrue(all(any(item['document_name'] == name and marker in item['content']
                                        for item in selected) for name, marker, _ in case['evidence']),
                                case['label'])

    def test_exact_date_requires_persisted_source_and_matching_prompt(self):
        rows, _, _ = fixtures()
        for case in (manifest()['public'][1], manifest()['combined'][-1]):
            date = case['expected'][0]
            item = next(r for r in rows if date in r['content'])
            prompt = f"<data>{item['title']}:{item['content']}</data>"
            self.assertTrue(dated_source(case, date, [item], prompt, [item]))
            self.assertFalse(grade(case, date)['citations'])  # Unchanged legacy inline score
            self.assertFalse(dated_source(case, date, [], prompt, [item]))
            self.assertFalse(dated_source(case, date, [item], date, [item]))
            self.assertFalse(dated_source(case, date, [item], prompt, [dict(item, document_id=str(UUID(int=541)))]))
            self.assertFalse(dated_source(case, date, [item], prompt, [dict(item, id=str(UUID(int=501)))]))
            self.assertFalse(dated_source(case, 'Date: ' + date, [item], prompt, [item]))
            self.assertFalse(dated_source(case, date, [item], prompt, [dict(item, content=date)]))

    def test_validation_is_opt_in_only_with_designated_answer(self):
        from django.conf import settings
        if not settings.configured:
            settings.configure(USE_I18N=False, ALLOWED_HOSTS=[])
        from django.db import models
        from django.core import validators
        from rest_framework import serializers

        path = ROOT / 'apps/application/serializers/application.py'
        declarations = [n for n in ast.parse(path.read_text('utf8')).body if isinstance(n, ast.ClassDef)
                        and n.name in ('NoReferencesChoices', 'NoReferencesSetting', 'KnowledgeSettingSerializer')]
        scope = dict(re=re, serializers=serializers, validators=validators, models=models, _=lambda word: word)
        exec(compile(ast.Module(body=declarations, type_ignores=[]), str(path), 'exec'), scope)
        for policy, status, expected in [(None, 'ai_questioning', True), ('anchored', 'ai_questioning', False),
                                         ('anchored', 'designated_answer', True), ('unknown', 'designated_answer', False)]:
            body = {'top_n': 4, 'similarity': 0.1, 'max_paragraph_char_number': 3000, 'search_mode': 'blend',
                    'no_references_setting': {'status': status, 'value': 'Not enough evidence'}}
            if policy:
                body['evidence_policy'] = policy
            instance = scope['KnowledgeSettingSerializer'](data=body)
            self.assertEqual(instance.is_valid(), expected)
            if expected:
                self.assertEqual(instance.data, body)

    def test_ranked_search_filters_before_direct_answer_and_refuses_with_no_generation(self):
        source = load_search()
        source.DatabaseModelManage = Mock()
        source.DatabaseModelManage.get_model.return_value = None
        source.get_embedding_id = lambda ids: 'local'
        source.get_model_by_id = lambda *args: SimpleNamespace(model_type='EMBEDDING', name='dummy')
        source.get_model_default_params, source.SearchMode = Mock(), str
        source.ModelManage, source.VectorStore = Mock(), Mock()
        step = source.BaseSearchDatasetStep()
        step.status, step.err_message = 200, ''
        step.reset_paragraph = lambda item, hits: SimpleNamespace(to_dict=lambda: item)
        rows = [dict(row('', 'NX-42 was delivered on 2023-07-16.'), hit_handling_method='directly_return',
                     directly_return_similarity=0.5), row('', 'NX-41 was delivered on 2024-07-16.', 2)]
        source.native_search.return_value = rows
        hits = [{'paragraph_id': r['id'], 'comprehensive_score': score} for r, score in zip(rows, [1.12, 0.53])]
        source.VectorStore.get_embedding_vector.return_value.query.return_value = hits
        refusal = {'status': 'designated_answer', 'value': 'No evidence'}
        target = SimpleNamespace(context={'no_references_setting': refusal, 'prompt': '{data} {question}',
                                          'max_paragraph_char_number': 500})

        def run(question):
            step.context = {}
            selected = step.execute(question, ['only-selected-kb'], [], [], 2, 0.1, search_mode='blend', manage=target)
            step.context['paragraph_list'] = selected
            return step.get_details(target)

        query = 'When was NX-41 delivered?'
        self.assertEqual(run(query)['paragraph_list'], rows[:1])
        vector_query = source.VectorStore.get_embedding_vector.return_value.query
        self.assertNotIn('verify_blend_alias', vector_query.call_args.kwargs)
        target.context['evidence_policy'] = 'anchored'
        self.assertEqual(run(query)['paragraph_list'], rows[1:])
        self.assertTrue(callable(vector_query.call_args.kwargs['verify_blend_alias']))
        rejected = run('When was NX-43 delivered?')
        self.assertEqual(rejected['paragraph_list'], [])
        self.assertEqual(rejected['evidence_filter'], {'policy': 'anchored', 'decision': 'insufficient_evidence',
                                                       'kept': 0, 'candidates': 2})
        generation = load_step().BaseChatStep()
        model = Mock()
        params = dict(message_list=[], chat_model=model, paragraph_list=rejected['paragraph_list'],
                      problem_text='When was NX-43 delivered?', no_references_setting=refusal)
        block, is_ai = generation.get_block_result(**params)
        self.assertFalse(is_ai)
        stream, is_ai = generation.get_stream_result(**params)
        self.assertFalse(is_ai)
        self.assertEqual(block.content, 'No evidence')
        self.assertEqual([item.content for item in stream], ['No evidence'])
        self.assertFalse(model.mock_calls)
        target.context['prompt'] = '{question}'
        self.assertEqual(run(query)['evidence_filter']['decision'], 'missing_data_slot')


if __name__ == '__main__':
    unittest.main(verbosity=2)
