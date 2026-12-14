"""Audit the opt-in final gate independently from vector scoring and generation."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_rag_evidence import anchored_rows, fixtures, row, sections
from knowledge.vector.compound_retrieval import compound_plan, select_compound
from knowledge.vector.retrieval_aliases import match_alias, select_hits


def requirement(entity, topic, alias=None, requested=None):
    return dict(entity=entity, topic=topic, entity_text=alias or entity, topic_text=requested or topic)


def plans():
    return [
        ('好奇号是哪天发射的，着陆在哪个陨石坑？',
         [requirement('Curiosity', 'launched', '好奇号', '发射'), requirement('Curiosity', '着陆', '好奇号')],
         ['2011-11-26', 'Gale Crater']),
        ('MER-A 和 MER-B 在火星上分别降落在哪里？',
         [requirement(e, '着陆', requested='降落') for e in ('MER-A', 'MER-B')],
         ['Gusev Crater', 'Meridiani Planum']),
        ('高效视频编码和通用视频编码的批准日期分别是什么？',
         [requirement('H.265', 'approval', '高效视频编码', '批准'), requirement('H.266', 'approval', '通用视频编码', '批准')],
         ['2015-04-29', '2020-08-29']),
        ('吴哥窟和婆罗浮屠寺庙群分别哪年列入世界遗产？',
         [requirement('Angkor', 'World Heritage', '吴哥窟', '世界遗产'),
          requirement('Borobudur Temple Compounds', 'World Heritage', '婆罗浮屠寺庙群', '世界遗产')],
         ['1992', '1991']),
    ]


def sources():
    records = fixtures()[0]
    raw = (Path(__file__).parent / 'fixtures/rag-public/alias-holdout.md').read_bytes()
    records.extend(row(title, content, i + 20) for i, (title, content) in enumerate(sections(raw)))
    return records


def evidence(markers):
    return [next(p for p in sources() if marker in p['content']
                 and (len(marker) != 4 or 'World Heritage' in p['content'])) for marker in markers]


def hints(rows, plan):
    return [dict(paragraph_id=record['id'], alias_match=True, alias_plan=plan, alias_parts=[item])
            for record, item in zip(rows, plan)]


class CompoundTests(unittest.TestCase):
    def test_both_parts_required_and_order_preserved(self):
        for query, plan, markers in plans():
            with self.subTest(query=query):
                a, b = evidence(markers)
                hits = hints([a, b], plan)
                self.assertEqual(anchored_rows(query, [b, a], hits[::-1], 3000), [b, a])
                for alone, hint in zip((a, b), hits):
                    self.assertEqual(anchored_rows(query, [alone], [hint], 3000), [])
                self.assertEqual(anchored_rows(query, [a, b], hits, len(a['content']) + 40), [])
                self.assertEqual(anchored_rows(query, [a, dict(b, knowledge_id='other')], hits, 3000), [])
                self.assertEqual(anchored_rows(query, [dict(a, hit_handling_method='directly_return'), b], hits, 3000), [])
                self.assertEqual(anchored_rows(query.replace('？', '，门票价格是多少？'), [a, b], hits, 3000), [])

    def test_hints_do_not_certify_a_fact_or_another_entity(self):
        q, plan, markers = plans()[2]
        a, b = evidence(markers)
        hits = hints([a, b], plan)
        for wrong in ('H.2660 has the approval date 2020-08-29.',
                      'H.266 has an approval date. An event was held on 2020-08-29.',
                      'H.266 approval date unknown. Source https://example.invalid/2020-08-29/'):
            self.assertFalse(anchored_rows(q, [a, dict(b, title='', content=wrong)], hits, 3000), wrong)
        self.assertFalse(anchored_rows(q, [a, a], hits, 3000))

    def test_complete_public_matrix_without_model_or_rank_assumptions(self):
        from verify_rag_compound import CASES, HERITAGE, NEGATIVE, PLAIN, PLAIN_NEGATIVE, TECH
        from verify_rag_matrix import inputs

        folder = Path(__file__).parent / 'fixtures/rag-public'
        files = inputs()[0]
        files[TECH] = (folder / TECH).read_bytes()
        for docs, rules, questions, negatives in (
            (files, self.rules(), CASES, NEGATIVE),
            ({HERITAGE: (folder / HERITAGE).read_bytes()}, [], PLAIN, PLAIN_NEGATIVE),
        ):
            records = {}
            for name, raw in docs.items():
                for pos, (title, text) in enumerate(sections(raw), 1):
                    entry = dict(row(title, text, len(records) + 1), file_name=name, position=pos)
                    records[entry['id']] = entry
            rows = list(records.values())
            origins = {p['id']: (p['knowledge_id'], p['title'], p['content']) for p in rows}
            candidates = [{'paragraph_id': p['id']} for p in rows]
            for query, *targets in [*questions, *[(q,) for q in negatives]]:
                with self.subTest(query=query):
                    plan = compound_plan(query, rules)
                    hints_by_id = {p['id']: (p['knowledge_id'], plan) for p in rows} if plan else {}
                    found = select_compound(candidates, hints_by_id, origins, 20, query)
                    report = {}
                    selected = anchored_rows(query, rows, found, 3000, report)
                    if not targets:
                        self.assertEqual(selected, [])
                        continue
                    positions = report['coverage']['source_positions']
                    self.assertEqual(len(positions), len(targets))
                    self.assertEqual(len(selected), len(set(positions)))
                    for rank, (name, position, marker) in zip(positions, targets):
                        source = selected[rank - 1]
                        self.assertEqual((source['file_name'], source['position']), (name, position))
                        self.assertIn(marker, source['content'])

    def test_untranslated_pair_with_exact_scoping(self):
        a, b = row('库存', '甲仓的库存为 50 件。'), row('库存', '乙仓的库存为 48 件。', 2)
        query = '甲仓和乙仓的库存分别是多少？'
        self.assertEqual(anchored_rows(query, [a, b], [], 1000), [a, b])
        self.assertFalse(anchored_rows(query, [a], [], 1000))
        self.assertFalse(anchored_rows(query, [a, dict(b, content='乙仓的库存未知。')], [], 1000))
        c = row('验收', '甲仓的验收日期为 2022-07-01。', 3)
        query = '甲仓的库存和验收日期分别是多少？'
        self.assertEqual(anchored_rows(query, [a, c], [], 1000), [a, c])
        self.assertFalse(anchored_rows(query, [a, b], [], 1000))

    def test_real_retriever_plan_and_source_positions(self):
        rules = self.rules()
        for query, _, markers in plans():
            rows = evidence(markers)[::-1]
            sources_by_id = {p['id']: (p['knowledge_id'], p['title'], p['content']) for p in rows}
            plan = compound_plan(query, rules)
            self.assertEqual(len(plan), 2)
            candidates = [{'paragraph_id': p['id']} for p in rows]
            matched = {p['id']: (p['knowledge_id'], plan) for p in rows}
            found = select_compound(candidates, matched, sources_by_id, 3, query)
            report = {}
            self.assertEqual(anchored_rows(query, rows, found, 3000, report), rows)
            self.assertEqual(report['coverage'], {'required': 2, 'matched': 2, 'state': 'complete',
                                                  'source_positions': [2, 1]})
            self.assertFalse(anchored_rows(query, rows[:1], found[:1], 3000, report))
            self.assertEqual(report['coverage']['matched'], 1)
            self.assertNotIn('source_positions', report['coverage'])

    @staticmethod
    def rules():
        path = Path(__file__).parent / 'fixtures/rag-public/compound-v1.json'
        return json.loads(path.read_text('utf-8-sig'))['retrieval_aliases_v1']

    def test_dotted_ids_and_literal_edition_require_real_qualifiers(self):
        rows = sources()
        records = {p['id']: (p['knowledge_id'], p['title'], p['content']) for p in rows}
        candidates = [{'paragraph_id': p['id']} for p in rows]
        path = Path(__file__).parent / 'fixtures/rag-public/alias-holdout.json'
        cases = json.loads(path.read_text('utf-8-sig'))
        cases.extend([{'query': 'What is the H.265.1 approval date?', 'expected': []},
                      {'query': '高效视频编码第一版何时获批？', 'expected': []}])
        for case in cases:
            query = case['query']
            plan = match_alias(query, self.rules())
            choices = {pid: (owner, plan) for pid, (owner, _, _) in records.items()} if plan else {}
            found = select_hits(candidates, choices, records, 20)
            selected = anchored_rows(query, rows, found, 3000)
            self.assertEqual(len(selected), int(bool(case['expected'])), query)
            for token in case['expected']:
                self.assertIn(token, selected[0]['content'])

    def test_parallel_dates_require_heading_intro_sibling_and_precise_subject(self):
        query = '旅行者二号是哪天进入星际空间的，好奇号是哪天发射的？'
        plan = compound_plan(query, self.rules())
        a, b = evidence(['2018-11-05', '2011-11-26'])
        found = hints([a, b], plan)
        line = 'For Voyager 2 it was 2018-11-05.'
        self.assertIn(line, a['content'])
        bad = [dict(a, title='Voyager history')]
        for old, new in [
            ('reached interstellar space', 'went on missions'),
            ('The entry date', 'The maintenance date'),
            ('Voyager 1', 'Satellite 1'),
            (line, 'For Voyager 20 it was 2018-11-05.'),
            (line, 'For Voyager 2 and Voyager 3 it was 2018-11-05.'),
            (line, 'For Voyager 2 it was 2018-11-05 or 2018-11-08.'),
            (line, line + ' For Voyager 2 it was 2018-11-08.'),
            (line, 'For Voyager 2 it was https://example.invalid/2018-11-05/'),
            (line, 'Voyager 2 is active. Voyager 1 reached interstellar space on 2012-08-25.'),
        ]:
            self.assertIn(old, a['content'])
            bad.append(dict(a, content=a['content'].replace(old, new)))
        for record in bad:
            self.assertFalse(anchored_rows(query, [record, b], found, 3000), record['content'])
        self.assertEqual(anchored_rows(query, [a, b], found, 3000), [a, b])

    def test_comparison_numeric_format_does_not_hide_additional_questions(self):
        query = '请比较松叶壶与银杏壶的容量，分别给出数值。'
        plan = [requirement(name, 'capacity', alias, '容量')
                for name, alias in [('Kettle 31', '松叶壶'), ('Kettle 52', '银杏壶')]]
        a = row('Pot', 'Kettle 31 has a capacity of 1.5 litres.')
        b = row('Pot', 'Kettle 52 has a capacity of 2 litres.', 2)
        unrelated = row('Other', 'Kettle 92 has a capacity of 5 litres.', 3)
        hits = hints([a, b], plan)
        records = [unrelated, b, a]
        rules = [{'entity': [p['entity'], p['entity_text']], 'topic': [p['topic'], p['topic_text']]}
                 for p in plan]

        def retrieve(question, rows):
            layout = compound_plan(question, rules)
            by_id = {p['id']: (p['knowledge_id'], layout) for p in rows} if layout else {}
            sources_by_id = {p['id']: (p['knowledge_id'], p['title'], p['content']) for p in rows}
            return select_compound([{'paragraph_id': p['id']} for p in rows], by_id, sources_by_id, 3, question)

        report = {}
        self.assertEqual(anchored_rows(query, records, retrieve(query, records), 3000, report), [b, a])
        self.assertEqual(report['coverage']['source_positions'], [2, 1])
        self.assertFalse(anchored_rows(query, records[:2], retrieve(query, records[:2]), 3000))
        self.assertEqual(anchored_rows(query, records, hits, 3000, report), [b, a])
        self.assertEqual(report['coverage']['source_positions'], [2, 1])
        self.assertFalse(anchored_rows(query, [a], hits[:1], 3000))
        self.assertFalse(anchored_rows(query, [a, dict(b, knowledge_id='other')], hits, 3000))
        for text in ['Kettle 52 has a large capacity.', 'Kettle 52 capacity: https://example.invalid/25',
                     'Kettle 52 has a large capacity. The package weighs 1 oz.']:
            self.assertFalse(anchored_rows(query, [a, dict(b, content=text)], hits, 3000))
        for extra in ['门票价格是多少？', '分别给出数值，门票价格是多少？',
                      '门票价格是多少，分别给出数值。', '分别给出数值和运费。']:
            q = query.split('，')[0] + '，' + extra
            self.assertFalse(anchored_rows(q, records, hits, 3000), q)
            self.assertFalse(anchored_rows(q, records, retrieve(q, records), 3000), q)
        literal = [row('容量', '松叶壶的容量为 320 毫升。'), row('容量', '银杏壶的容量为 410 毫升。', 2)]
        self.assertEqual(anchored_rows(query, literal, [], 3000), literal)

    def test_two_measurements_require_same_metric_and_unit(self):
        q = '砂纹卷和云纹卷哪个幅宽更大？请给出两个数值。'
        a = row('砂纹卷', '砂纹卷的幅宽为 86.5 厘米。')
        b = row('云纹卷', '云纹卷的幅宽为 72 厘米。', 2)
        report = {}
        self.assertEqual(anchored_rows(q, [b, a], [], 900, report), [b, a])
        self.assertEqual(report['coverage']['source_positions'], [2, 1])
        for text in ('云纹卷的幅宽为 92 毫米。', '云纹卷的幅宽为 99。', '云纹卷的长度为 102 厘米。',
                     '云纹卷的幅宽未提供。批号 72 厘米。', '云纹卷的幅宽为 https://example.invalid/72/',
                     '云纹卷的幅宽为 72 至 82 厘米。', '云纹卷已到货。另一个卷的幅宽为 72 厘米。',
                     '云纹卷的幅宽为 72 厘米。云纹卷的幅宽为 63 厘米。'):
            self.assertFalse(anchored_rows(q, [a, dict(b, content=text)], [], 900), text)
        self.assertFalse(anchored_rows(q, [a], [], 900))
        self.assertFalse(anchored_rows(q, [a, dict(b, knowledge_id='other')], [], 900))
        self.assertFalse(anchored_rows(q, [a, b], [], 25))
        self.assertFalse(anchored_rows(q + '门票价格是多少？', [a, b], [], 900))
        self.assertFalse(anchored_rows(q.replace('两个数值', '两个数值和售价'), [a, b], [], 900))

    def test_numeric_comparison_uses_real_alias_plan_but_not_metadata_as_evidence(self):
        labels = [('红梨纸卷', '桐红'), ('石青纸卷', '花青')]
        query = '桐红与花青哪个纸宽更小？请给出两个数值。'
        rules = [{'entity': [n, alias], 'topic': ['幅宽', '纸宽']} for n, alias in labels]
        plan = compound_plan(query, rules)
        a, b = row('产品批次', '红梨纸卷的幅宽约为 0.92 米。'), row('产品批次', '石青纸卷的幅宽为 1 米。', 2)
        values = {x['id']: (x['knowledge_id'], x['title'], x['content']) for x in [b, a]}
        ranked = [{'paragraph_id': pid} for pid in values]
        hits = select_compound(ranked, {pid: (owner, plan) for pid, (owner, _, _) in values.items()}, values, 3, query)
        self.assertEqual(anchored_rows(query, [b, a], hits, 900), [b, a])
        for invalid in ('石青纸卷的幅宽为 100 厘米。', '石青纸卷的长度为 1 米。', '石青纸卷的幅宽未公布。'):
            self.assertFalse(anchored_rows(query, [a, dict(b, content=invalid)], hits, 900))
        self.assertFalse(anchored_rows(query + '还需报价。', [a, b], hits, 900))

    def test_explicit_two_sources_do_not_collapse_or_use_duplicate_text(self):
        q, plan, markers = plans()[2]
        a, b = evidence(markers)
        combined = dict(a, content=a['content'] + '\n' + b['content'])
        hits = [dict(paragraph_id=a['id'], alias_match=True, alias_plan=plan, alias_parts=plan)]
        self.assertEqual(anchored_rows(q, [combined], hits, 3000), [combined])
        self.assertFalse(anchored_rows(q + '请结合两段资料。', [combined], hits, 3000))


if __name__ == '__main__':
    unittest.main(verbosity=2)
