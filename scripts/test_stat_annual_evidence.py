"""National statistical bulletin regressions; no network, model, database or application startup."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'apps'))

from application.chat_pipeline.stat_annual_evidence import annual_rows


def row(year, text, key, url=''):
    return {'id': key, 'knowledge_id': 'public', 'title': f'{year}年国民经济和社会发展统计公报',
            'content': text + ('\n原始来源：' + url if url else ''), 'hit_handling_method': 'optimization'}


# NBS annual bulletins, 二、农业, second paragraph. The year is prepended to the first sentence;
# the 早稻 clause is separated as a sentence. IDs and rank carry no evidence.
EARLIER = row(2024, '2024年全年粮食产量70650万吨，比上年增加1109万吨，增产1.6%。早稻产量2817万吨，减产0.6%。',
              'a', 'https://www.stats.gov.cn/sj/zxfb/202502/t20250228_1958817.html')
LATER = row(2025, '2025年全年粮食产量71488万吨，比上年增加838万吨，增产1.2%。早稻产量2851万吨，增产1.2%。',
            'b', 'https://www.stats.gov.cn/sj/zxfb/202602/t20260228_1962662.html')
SEASONAL = dict(row(2025, '2025年全国夏粮总产量14974.6万吨，每公顷产5634.1公斤。', 'c'),
                title='2025年粮食产量数据公告 2025-12-12')
TOTAL = '2025年国民经济和社会发展统计公报中，全年粮食产量是多少万吨？较上年多多少万吨？'
HARVEST = '按2025年度统计公报的整数口径，全国这一年总共收了多少粮，比前一年多收了多少？两项均用万吨。'
RATE = '据2024年统计公报，全国早稻收了多少万吨？同比增产还是减产，幅度多大？'


class AnnualEvidenceTests(unittest.TestCase):
    def test_original_queries_preserve_exact_supporting_source(self):
        rows = [SEASONAL, EARLIER, LATER]
        for query, expected in ((TOTAL, LATER), (HARVEST, LATER), (RATE, EARLIER)):
            for ranked in (rows, rows[::-1]):
                with self.subTest(query=query, first=ranked[0]['id']):
                    self.assertEqual(annual_rows(query, ranked, 3000), [expected])
                    without = [r for r in ranked if r != expected]
                    self.assertEqual(annual_rows(query, without, 3000), [])

    def test_other_year_crop_direction_and_source_layout(self):
        # Same 2025 bulletin, another crop at a semicolon, not a hard-coded case/ID.
        source = row(2025, '其中，玉米产量30124万吨，增产2.1%；大豆产量2091万吨，比上年增产1.3%。', 'other')
        query = RATE.replace('2024', '2025').replace('早稻', '大豆')
        self.assertEqual(annual_rows(query, [LATER, source], 500), [source])
        self.assertEqual(annual_rows(RATE.replace('2024', '2025'), [EARLIER, LATER], 500), [LATER])
        self.assertEqual(annual_rows(TOTAL.replace('2025', '2024'), [LATER, EARLIER], 500), [EARLIER])
        embedded = dict(EARLIER, title='', content='## ' + EARLIER['title'] + '\n' + EARLIER['content'])
        self.assertEqual(annual_rows(RATE, [embedded], 500), [embedded])

    def test_publication_date_url_or_title_alone_cannot_prove_a_fact(self):
        for bad in (dict(EARLIER, title=EARLIER['title'] + '（2025-02-28）'),
                    dict(EARLIER, title=LATER['title']), dict(LATER, title='某省' + LATER['title']),
                    dict(LATER, title='2025年粮食产量数据公告'), dict(LATER, is_active=False),
                    dict(LATER, title=LATER['title'] + LATER['content'], content='无数据。'),
                    dict(LATER, content='https://example.org/' + LATER['content'].splitlines()[0])):
            with self.subTest(bad=bad):
                self.assertEqual(annual_rows(TOTAL, [bad], 3000), [])

    def test_amount_and_change_must_be_for_the_same_metric_and_year(self):
        for text in ('全年粮食产量71488万吨，增产1.2%。', '粮食产量71488万吨，大豆比上年增加838万吨。',
                     '全年粮食产量71488万吨。比上年增加838万吨。', '夏粮产量71488万吨，比上年增加838万吨。',
                     '全年粮食产量71488万吨，比上月增加838万吨。', '全年粮食产量71488万吨，比上年增加838吨。',
                     '全年粮食产量71488万吨，比上年减少838万吨。', '全年粮食产量71488万吨，比上年增加838万吨左右。',
                     '全年粮食产量71488.2万吨，比上年增加838万吨。'):
            with self.subTest(text=text):
                self.assertEqual(annual_rows(HARVEST, [row(2025, text, 'decoy')], 500), [])
        halves = [row(2025, '全年粮食产量71488万吨。', 'one'), row(2025, '比上年增加838万吨。', 'two')]
        self.assertEqual(annual_rows(TOTAL, halves, 500), [])

    def test_unsigned_change_or_another_crop_or_unit_is_not_a_rate(self):
        for text in ('早稻产量2817万吨，0.6%。', '早稻产量2817万吨，减产0.6个百分点。',
                     '早稻产量2817万吨，减产0.6万吨。', '早稻产量2817万吨，玉米减产0.6%。',
                     '早稻产量2817万吨，减产0.6%至0.8%。', '早稻产量2817万吨。晚稻产量2851万吨，减产0.6%。',
                     '预计早稻产量2817万吨，减产0.6%。', '某省早稻产量2817万吨，减产0.6%。'):
            with self.subTest(text=text):
                self.assertEqual(annual_rows(RATE, [row(2024, text, 'decoy')], 500), [])

    def test_ranking_original_budget_and_no_direct_truncation(self):
        prefix = LATER['content'].split('。')[0] + '。'
        budget = len(LATER['title']) + 1 + len(prefix)
        direct = dict(LATER, hit_handling_method='directly_return')
        shorter = dict(LATER, id='shorter', content=prefix)
        self.assertEqual(annual_rows(TOTAL, [direct], budget), [])
        self.assertEqual(annual_rows(TOTAL, [direct, shorter], budget), [shorter])
        self.assertEqual(annual_rows(TOTAL, [LATER, shorter], budget), [dict(LATER, content=prefix)])
        self.assertEqual(annual_rows(TOTAL, [LATER], budget - len('万吨，增产1.2%。')), [])
        self.assertEqual(annual_rows(TOTAL, [direct], len(direct['title']) + 1 + len(direct['content'])), [direct])
        self.assertEqual(annual_rows(TOTAL, [LATER], 0), [])

    def test_unresolved_modifiers_do_not_become_an_answer(self):
        for query in (TOTAL + '另请给出价格。', HARVEST + '请同时给出播种面积。',
                      RATE.replace('全国', '广西'), TOTAL.replace('较上年', '较上月')):
            with self.subTest(query=query):
                self.assertEqual(annual_rows(query, [EARLIER, LATER], 500), [])

    def test_conflicting_values_or_directions_do_not_certify_a_pair(self):
        for text in ('全年粮食产量71488万吨，比上年增加838万吨，减产1.2%。',
                     '全年粮食产量71488万吨，比上年增加838万吨。全年粮食产量70650万吨，比上年增加1109万吨。'):
            with self.subTest(text=text):
                self.assertEqual(annual_rows(TOTAL, [row(2025, text, 'conflict')], 500), [])

    def test_conflicting_ranked_sources_abstain_in_either_order(self):
        for query, original, change in ((TOTAL, LATER, ('71488', '71487')),
                                        (HARVEST, LATER, ('838', '839')),
                                        (RATE, EARLIER, ('0.6%', '0.7%')),
                                        (RATE, EARLIER, ('减产', '增产'))):
            other = dict(original, id='alternative', content=original['content'].replace(*change))
            with self.subTest(change=change):
                self.assertEqual(annual_rows(query, [original, other], 3000), [])
                self.assertEqual(annual_rows(query, [other, original], 3000), [])
                self.assertEqual(annual_rows(query, [original, dict(original, id='copy')], 3000), [original])

    def test_unrelated_questions_reach_other_filters(self):
        for query in ('2025年7月10日的夏粮公告给出的全国夏粮总产量和每公顷产量分别是多少？',
                      '2025年全国咖啡豆总产量是多少万吨？', '2024年统计公报什么时候发布？',
                      '2025年统计公报中，粮食播种面积比上年增加多少？', '2025年统计公报的粮食产量同比增幅是多少？',
                      '2025年统计公报中城镇新增就业人数是多少？'):
            self.assertIsNone(annual_rows(query, [EARLIER, LATER], 500))


if __name__ == '__main__':
    unittest.main()
