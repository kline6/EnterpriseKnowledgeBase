"""Strict SIMPLE evidence: mixed-script qualifiers, missing values and numeric precision."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'apps'))

from application.chat_pipeline.evidence import anchored_rows


def row(key, content, title=''):
    return dict(id=key, title=title, content=content, knowledge_id='public', hit_handling_method='optimization')


class StrictScopeTests(unittest.TestCase):
    def test_mixed_script_scope_and_same_metric(self):
        first = row('a', '2024年GDP初步核算的国内生产总值为1349084亿元。')
        final = row('b', '2024年GDP最终核实的国内生产总值为1348066亿元。')
        both = [first, final]
        question = '2024年GDP最终核实的国内生产总值是多少？'
        self.assertEqual(anchored_rows(question, both, [], 5000), [final])
        self.assertEqual(anchored_rows(question, [first], [], 5000), [])
        self.assertEqual(anchored_rows(question.replace('GDP', '北京市GDP'), both, [], 5000), [])
        self.assertEqual(anchored_rows(question.replace('最终核实', '初步核算'), both, [], 5000), [first])

    def test_non_gdp_stage_is_not_interchangeable(self):
        early = row('a', '2026年CPI初步核算的指数为104.1。')
        late = row('b', '2026年CPI最终核算的指数为104.2。')
        self.assertEqual(anchored_rows('2026年CPI最终核算的指数是多少？', [early, late], [], 5000), [late])

    def test_time_is_not_a_date_or_an_unrelated_clock(self):
        day = row('a', '网上填报截止日期为2026年4月30日。咨询窗口开放时间为09:30。')
        full = row('b', '网上填报截止日期为2026年4月30日17时35分。')
        iso = row('c', '网上填报截止日期为2026年4月30日17:35。')
        hour = row('d', '网上填报截止日期为2026年4月30日17时。')
        q = '网上填报截止日期是几点几分？'
        self.assertEqual(anchored_rows(q, [day, full, iso, hour], [], 5000), [full, iso])
        self.assertEqual(anchored_rows(q.replace('几点几分', '几时几分'), [day], [], 5000), [])
        self.assertEqual(anchored_rows(q.replace('几点几分', '哪天'), [day], [], 5000), [day])

    def test_unpublished_number_is_not_a_price(self):
        missing = row('a', '蓝河一号桥的建设费用待核实，尚未公布。工程历时168天。')
        explicit = row('b', '蓝河一号桥的建设费用为800万元。通车日期尚未公布。')
        self.assertEqual(anchored_rows('蓝河一号桥的建设费用是多少？',
                                       [missing, explicit], [], 5000), [explicit])

    def test_numeric_equality_does_not_relax_disagreement(self):
        title = '2024年粮食产量数据公告 2024-12-13 表1'
        a = row('a', '2024年全国夏粮总产量14989.0万吨，每公顷产5628.0公斤。', title)
        b = row('b', '2024年全国夏粮总产量14989.00万吨，每公顷产5628公斤。', title)
        c = row('c', '2024年全国夏粮总产量14989.01万吨，每公顷产5628公斤。', title)
        q = '2024-12-13公告表1夏粮总产量和单产是多少？'
        self.assertEqual(anchored_rows(q, [a, b], [], 5000), [a, b])
        self.assertEqual(anchored_rows(q, [a, c], [], 5000), [])


class DefaultScopeTests(unittest.TestCase):
    def select(self, query, candidates, hits=()):
        from application.chat_pipeline.evidence import default_rows
        return default_rows(query, candidates, hits, 5000)

    def test_version_mismatch_and_partial(self):
        first = row('a', '2024年GDP初步核算的国内生产总值为1349084亿元。')
        final = row('b', '2024年GDP最终核实的国内生产总值为1348066亿元。')
        q = '2024年GDP最终核实的国内生产总值是多少？'
        self.assertEqual(self.select(q, [first, final]), [final])
        self.assertEqual(self.select(q, [first]), [])
        self.assertEqual(self.select('2024年GDP初步核算和2024年GDP最终核实的国内生产总值分别是多少？', [first]), [first])

    def test_year_changes_preserve_undated_and_other_language(self):
        earlier = row('a', '2023年报告数据如下。')
        related = row('b', '统计口径调整说明。')
        q = '2025年统计公报，全年粮食产量是多少万吨？较上年多多少万吨？'
        self.assertEqual(self.select(q, [earlier, related]), [related])
        for question in ('Please compare the 2023 and 2025 releases.', '这两年有什么变化？'):
            self.assertEqual(self.select(question, [earlier, related]), [earlier, related])

    def test_explicit_comparison_without_other_numbered_item(self):
        first = row('a', '高新一号桥的桥长为210米。')
        third = row('c', '高新三号桥的桥长为310米。')
        q = '高新一号桥和高新二号桥哪个桥长更长？'
        self.assertEqual(self.select(q, [third, first]), [first])

    def test_scope_filter_does_not_override_direct_answer_or_alias(self):
        old = row('a', '2024年CPI初步核算的指数为104。')
        q = '2024年CPI最终核算的指数是多少？'
        for hint in ({'alias_match': True}, {'alias_plan': ['a', 'b']}):
            self.assertEqual(self.select(q, [old], [hint]), [old])
        direct = dict(old, hit_handling_method='directly_return')
        self.assertEqual(self.select(q, [direct]), [direct])


if __name__ == '__main__':
    unittest.main(verbosity=2)
