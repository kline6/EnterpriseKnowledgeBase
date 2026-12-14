"""Offline tests on dated public statistical cards. No search, indexing, or model calls."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'apps'))

from application.chat_pipeline.stat_edition_evidence import stat_edition_rows


def card(key, title, statement, source):
    return {'id': key, 'title': title, 'content': f'{statement}\n原始来源：{source}\n',
            'knowledge_id': 'public', 'hit_handling_method': 'optimization'}


JULY = card('july', '2025年夏粮产量数据公告 2025-07-10', '2025年全国夏粮总产量14973.8万吨，每公顷产5633.8公斤。',
            'https://www.stats.gov.cn/sj/zxfb/202507/t20250710_1960379.html')
DEC = card('dec', '2025年粮食产量数据公告 2025-12-12 表1', '2025年全国夏粮总产量14974.6万吨，每公顷产5634.1公斤。',
           'https://www.stats.gov.cn/sj/zxfb/202512/t20251212_1962049.html')
ANNUAL = card('annual', '2025年国民经济和社会发展统计公报',
              '2025年全年粮食产量71488万吨，比上年增加838万吨，增产1.2%。早稻产量2851万吨，增产1.2%。',
              'https://www.stats.gov.cn/sj/zxfb/202602/t20260228_1962662.html')
JULY_QUERY = '2025年7月10日的夏粮公告给出的全国夏粮总产量和每公顷产量分别是多少？保留一位小数。'
DEC_QUERY = '按2025年12月12日粮食公告表1修正后的口径，夏收粮食全国共收多少万吨、每公顷多少公斤？保留一位小数。'


class EditionEvidenceTests(unittest.TestCase):
    def test_exact_dated_national_cards_with_other_editions_ranked_higher(self):
        for question, target, wrong in [(JULY_QUERY, JULY, DEC), (DEC_QUERY, DEC, JULY)]:
            with self.subTest(question=question):
                self.assertEqual(stat_edition_rows(question, [wrong, ANNUAL, target], 2000), [target])
                self.assertEqual(stat_edition_rows(question, [wrong, ANNUAL], 2000), [])

    def test_other_release_and_per_area_notation(self):
        old = card('old', '2024年夏粮产量数据公告 2024年7月12日',
                   '2024年全国夏粮总产量14977.9万吨，单位面积产量5628.0公斤/公顷。',
                   'https://www.stats.gov.cn/xxgk/sjfb/zxfb2020/202407/t20240712_1955558.html')
        query = '2024-07-12公告夏粮总产量和单产（1位小数）'
        self.assertEqual(stat_edition_rows(query, [DEC, JULY, old], 2000), [old])

    def test_date_is_not_a_bag_of_numbers_or_a_url(self):
        for title in ('2025年粮食产量数据公告 2025-12-11', '2025年粮食产量数据公告 2025-12-120',
                      '2025年粮食产量数据公告 2025-12-11 2025-12-12',
                      '2025年粮食产量数据公告 https://example.invalid/2025-12-12',
                      '2025年粮食产量数据公告 2025-12-12 表2', '2025年粮食产量数据公告 2025-12-12 预产数'):
            with self.subTest(title=title):
                row = dict(DEC, title=title, document_name='2025-12-12', meta={'date': '2025-12-12'})
                self.assertEqual(stat_edition_rows(DEC_QUERY, [row], 2000), [])
        self.assertEqual(stat_edition_rows(DEC_QUERY.replace('12月12日', '2月30日'), [DEC], 2000), [])

    def test_complete_coherent_subject_and_units_are_required(self):
        for source in ('2025年全国夏粮总产量14973.8万吨。', '2025年全国夏粮每公顷产5633.8公斤。',
                       '2025年全国夏粮总产量14973.8万吨，小麦每公顷产5987.9公斤。',
                       '2025年全国夏粮总产量14973.8万吨，每亩产375.6公斤。',
                       '2025年全国夏粮总产量14973.8吨，每公顷产5633.8公斤。',
                       '2025年全国夏粮总产量14973.8万吨，每公顷产5633.8公斤/亩。',
                       '2025年全国夏粮总产量14973.8万吨，每公顷产未知。备选：5633.8公斤。',
                       '2024年全国夏粮总产量14977.9万吨，每公顷产5628.0公斤。',
                       '2025年全国早稻总产量2851.3万吨，每公顷产6011.9公斤。',
                       '2025年山东夏粮总产量2716.5万吨，每公顷产6750.4公斤。',
                       'https://example.invalid/2025年全国夏粮总产量14973.8万吨，每公顷产5633.8公斤。'):
            with self.subTest(source=source):
                self.assertEqual(stat_edition_rows(JULY_QUERY, [dict(JULY, content=source)], 2000), [])

    def test_explicit_extra_field_and_contradictory_scope_abstain(self):
        for query in (JULY_QUERY + '还要播种面积。', JULY_QUERY.replace('全国夏粮', '全国秋粮'),
                      JULY_QUERY.replace('夏粮公告', '早稻公告'), DEC_QUERY + '请确认修正的原因。'):
            self.assertEqual(stat_edition_rows(query, [JULY, DEC], 2000), [], query)

    def test_visibility_budget_rank_and_no_mutation(self):
        another = dict(JULY, id='other')
        size = len(JULY['title']) + len(JULY['content']) + 1
        rows = [dict(JULY, is_active=False), DEC, another, JULY]
        before = [item.copy() for item in rows]
        self.assertEqual(stat_edition_rows(JULY_QUERY, rows, size * 2), [another, JULY])
        self.assertEqual(stat_edition_rows(JULY_QUERY, rows, size), [another])
        self.assertEqual(stat_edition_rows(JULY_QUERY, rows, size - 1), [])
        direct = dict(JULY, hit_handling_method='directly_return')
        self.assertEqual(stat_edition_rows(JULY_QUERY, [direct], size - 1), [])
        self.assertEqual(rows, before)

    def test_no_cross_row_completion_or_silent_disagreement(self):
        total = dict(JULY, id='a', content='2025年全国夏粮总产量14973.8万吨。')
        yield_only = dict(JULY, id='b', content='2025年全国夏粮每公顷产5633.8公斤。')
        wrong = dict(JULY, id='c', content=DEC['content'])
        self.assertEqual(stat_edition_rows(JULY_QUERY, [total, yield_only], 2000), [])
        self.assertEqual(stat_edition_rows(JULY_QUERY, [JULY, wrong], 2000), [])

    def test_only_visible_card_heading_can_supply_edition(self):
        inline = dict(DEC, title='', content='## ' + DEC['title'] + '\n' + DEC['content'])
        self.assertEqual(stat_edition_rows(DEC_QUERY, [inline], 2000), [inline])
        for body in ('2025-12-12\n' + DEC['content'], '发布日期待定。参阅2025-12-12。\n' + DEC['content']):
            self.assertEqual(stat_edition_rows(DEC_QUERY, [dict(DEC, title='粮食产量公告', content=body)], 2000), [])

    def test_alternative_crop_do_not_need_fixed_values_or_ids(self):
        other = card('independent', '2025年粮食产量数据公告 2025-12-12 表1',
                     '2025年全国早稻总产量2851.3万吨，单产6011.9公斤/公顷。',
                     'https://www.stats.gov.cn/sj/zxfb/202512/t20251212_1962049.html')
        query = DEC_QUERY.replace('夏收粮食', '早稻').replace('2025年12月12日', '2025-12-12')
        self.assertEqual(stat_edition_rows(query, [JULY, DEC, other], 2000), [other])

    def test_requested_table_must_be_explicit_in_heading(self):
        unmarked = dict(DEC, title=DEC['title'].removesuffix(' 表1'))
        self.assertEqual(stat_edition_rows(DEC_QUERY, [unmarked], 2000), [])
        self.assertEqual(stat_edition_rows(DEC_QUERY.replace('表1', '表9'), [unmarked, DEC], 2000), [])
        self.assertEqual(stat_edition_rows(DEC_QUERY, [unmarked, DEC], 2000), [DEC])

    def test_other_intents_belong_to_the_existing_filter(self):
        for query in ('2025年全国夏粮总产量是多少万吨？', '2025年7月10日是星期几？',
                      '2025年7月10日公告夏粮单产？', '比较夏粮和早稻的单位面积产量。'):
            self.assertIsNone(stat_edition_rows(query, [JULY, DEC], 2000), query)


if __name__ == '__main__':
    unittest.main(verbosity=2)
