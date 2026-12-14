"""Pure tests for opt-in two-fact retrieval. No model or database setup."""
import unittest

from knowledge.vector.compound_retrieval import compound_plan, select_compound, strip_numeric_suffix


class CompoundTests(unittest.TestCase):
    rules = [
        {"entity": ["E-10", "甲型"], "topic": ["flight", "首飞"]},
        {"entity": ["E-10", "甲型"], "topic": ["landing", "着陆"]},
        {"entity": ["E-11", "乙型"], "topic": ["landing", "着陆"]},
        {"entity": ["E-12", "丙型"], "topic": ["landing", "着陆"]},
    ]

    def test_directional_comparison_with_format_instruction(self):
        rules = [{"entity": [name, alt], "topic": ["capacity", "容量"]}
                 for name, alt in [("Box A", "甲型盒"), ("Box B", "乙型盒")]]
        for tail in ("？请给出两个数值。", "? 请给出两个数值!", "？", ""):
            query = "甲型盒和乙型盒哪个容量更大" + tail
            self.assertEqual(compound_plan(query, rules), [
                {"entity": "Box A", "topic": "capacity", "entity_text": "甲型盒", "topic_text": "容量"},
                {"entity": "Box B", "topic": "capacity", "entity_text": "乙型盒", "topic_text": "容量"},
            ])
            self.assertEqual([(part["entity"], part["topic"]) for part in compound_plan(query)],
                             [("甲型盒", "容量"), ("乙型盒", "容量")])
        self.assertEqual([p["entity"] for p in compound_plan("请问EX-21与EX-22哪个速度更低？")],
                         ["EX-21", "EX-22"])

    def test_direction_requires_exact_same_topic_and_two_distinct_entities(self):
        rules = [{"entity": [name, alt], "topic": ["capacity", "容量"]}
                 for name, alt in [("Box A", "甲型盒"), ("Box B", "乙型盒")]]
        for query in ("甲型盒与乙型盒哪个容量更大？请给出两个数值和价格。",
                      "甲型盒和乙型盒哪个容量更大？请给出两个数值。价格呢？",
                      "甲型盒和乙型盒哪个容量更大？请给出两个数值的来源。",
                      "甲型盒和乙型盒哪个容量更大并给出重量",
                      "甲型盒和乙型盒哪个容量与重量更大？请给出两个数值。",
                      "甲型盒和乙型盒哪个容量或重量更大？请给出两个数值。",
                      "甲型盒和乙型盒和丙型盒哪个容量更大？",
                      "甲型盒和甲型盒哪个容量更大？"):
            self.assertIsNone(compound_plan(query, rules), query)
            self.assertIsNone(compound_plan(query), query)
        self.assertIsNone(compound_plan("甲型盒和乙型盒哪个剩余容量更大？", rules))
        self.assertIsNone(compound_plan("甲型盒和乙型盒哪个容量更大？", rules[:1]))

    def test_directional_coverage_is_limited_to_the_original_candidate_pool(self):
        query = "EX-21与EX-22哪个速度更低？请给出两个数值。"
        plan = compound_plan(query)
        rows = [{"paragraph_id": str(rank), "similarity": 1 - rank / 100} for rank in range(1, 37)]
        plans = {row["paragraph_id"]: ("kb", plan) for row in rows}
        for rank in (30, 31):
            sources = {"1": ("kb", "", "EX-21 速度 30 km/h"),
                       str(rank): ("kb", "", "EX-22 速度 20 km/h")}
            hits = select_compound(rows, plans, sources, 3, query)
            expected = [rows[0], rows[1], rows[29] if rank == 30 else rows[2]]
            for actual, original in zip(hits, expected, strict=True):
                self.assertEqual(actual["paragraph_id"], original["paragraph_id"])
                self.assertEqual(actual["similarity"], original["similarity"])
            self.assertEqual(hits[0]["alias_query"], query)
            self.assertEqual(select_compound(rows, plans, sources, 1, query), rows[:1])

    def test_directional_subjects_must_not_be_synonyms_for_a_single_entity(self):
        rules = [{"entity": ["Box A", "标准盒", "甲型盒"], "topic": ["capacity", "容量"]}]
        self.assertIsNone(compound_plan("标准盒和甲型盒哪个容量更大？", rules))

    def test_numeric_response_format_keeps_both_facts(self):
        question = "请比较海星湾与杉树港的吞吐量"
        for suffix in ("，分别给出数值。", ", 分别给出数值!", "；分别给出数值？"):
            plan = compound_plan(question + suffix)
            self.assertEqual(strip_numeric_suffix(question + suffix), question)
            self.assertEqual(plan, compound_plan(question))
            self.assertEqual([p["topic"] for p in plan], ["吞吐量", "吞吐量"])

        rules = [{"entity": [name, alt], "topic": ["tonnage", "吞吐量"]}
                 for name, alt in [("Bay", "海星湾"), ("Port", "杉树港")]]
        bilingual = compound_plan(question + "，分别给出数值。", rules)
        self.assertEqual([(p["entity"], p["topic"]) for p in bilingual],
                         [("Bay", "tonnage"), ("Port", "tonnage")])
        self.assertEqual(strip_numeric_suffix(question + "，分别给出数值和单位。"),
                         question + "，分别给出数值和单位。")

    def test_real_qualifiers_after_comparison_are_not_a_format_hint(self):
        base = "请比较海星湾与杉树港的吞吐量"
        for suffix in ("，分别给出数值和费用。", "，分别给出数值。还需票价。",
                       "，另给第三个地点的价格，分别给出数值。", "，分别给出数值的来源。"):
            self.assertIsNone(compound_plan(base + suffix))

    def test_finds_two_related_anchors(self):
        for query, expected in [
            ("甲型何时首飞，何时着陆？", [("E-10", "flight"), ("E-10", "landing")]),
            ("甲型和乙型在哪里着陆？", [("E-10", "landing"), ("E-11", "landing")]),
            ("甲型何时首飞，乙型在哪里着陆？", [("E-10", "flight"), ("E-11", "landing")]),
        ]:
            plans = compound_plan(query, self.rules)
            self.assertEqual([(p["entity"], p["topic"]) for p in plans], expected)

    def test_no_glossary_for_explicit_conditions(self):
        for query, expected in [
            ("东港和西港的吞吐量分别是多少？", [("东港", "吞吐量"), ("西港", "吞吐量")]),
            ("东港的长度和宽度分别是多少？", [("东港", "长度"), ("东港", "宽度")]),
            ("东港的面积是多少，西港的长度是多少？", [("东港", "面积"), ("西港", "长度")]),
            ("Compare the approval of EX-1 and EX-2.", [("EX-1", "approval"), ("EX-2", "approval")]),
        ]:
            plans = compound_plan(query)
            self.assertEqual([(p["entity"], p["topic"]) for p in plans], expected)

    def test_ordinary_ambiguous_or_many_requests_remain_unmodified(self):
        for query in ("甲型在哪着陆？", "E-100 和乙型在哪着陆？", "甲型或乙型在哪着陆？",
                      "甲型和乙型和丙型在哪着陆？", "东港和西港和北港的面积分别是多少？",
                      "请给我一段简短、明确的介绍", "甲型首飞时的费用？",
                      "甲型和乙型在哪里着陆，另外门票价格是多少？",
                      "甲型和乙型在哪里着陆？还请提供价格",
                      "甲型和乙型在哪里着陆以及机票价格？"):
            self.assertIsNone(compound_plan(query, self.rules), query)

    def setUp(self):
        self.rows = [{"paragraph_id": str(i), "similarity": 1 - i / 100} for i in range(16)]
        self.plan = compound_plan("甲型和乙型在哪里着陆？", self.rules)
        self.plans = {str(i): ("kb", self.plan) for i in range(16)}

    def select(self, sources, k=3):
        return select_compound(self.rows, self.plans, sources, k)

    def test_reserves_two_slots_and_never_inflates_scores(self):
        rows = self.select({"5": ("kb", "E-11", "landing"), "12": ("kb", "E-10", "landing")})
        self.assertEqual([r["paragraph_id"] for r in rows], ["0", "5", "12"])
        self.assertEqual([r["similarity"] for r in rows], [1.0, 0.95, 0.88])
        self.assertEqual(rows[1]["alias_plan"], self.plan)
        self.assertEqual(rows[1]["alias_parts"], [self.plan[1]])
        self.assertEqual(rows[2]["alias_parts"], [self.plan[0]])
        self.assertNotIn("alias_plan", self.rows[5])

    def test_no_partial_promotion_or_cross_knowledge_join(self):
        self.plans["8"] = ("other", self.plan)
        for sources in [
            {"5": ("kb", "E-11", "landing"), "8": ("other", "E-10", "landing")},
            {"5": ("kb", "E-11", "landing"), "12": ("kb", "E-100", "landing")},
            {"5": ("kb", "E-11", "landing"), "12": ("kb", "E-10", "https://site.invalid/landing")},
        ]:
            self.assertEqual(self.select(sources), self.rows[:3])

    def test_only_one_kb_can_supply_internal_hints(self):
        self.plans["0"] = ("kb", self.plan)
        self.plans["1"] = ("other", self.plan)
        rows = self.select({"0": ("kb", "E-10", "landing"), "1": ("other", "E-11", "landing")})
        self.assertTrue(rows[0].get("alias_match"))
        self.assertNotIn("alias_plan", rows[1])
        self.assertEqual([r["paragraph_id"] for r in rows], ["0", "1", "2"])

    def test_one_joint_source_no_duplicates_and_partial_hint_only(self):
        rows = self.select({"9": ("kb", "E-10 and E-11", "landing")})
        self.assertEqual([r["paragraph_id"] for r in rows], ["0", "1", "9"])
        self.assertEqual(rows[2]["alias_parts"], self.plan)
        partial = self.select({"1": ("kb", "E-10", "landing")})
        self.assertEqual(partial[1]["alias_plan"], self.plan)
        self.assertEqual(partial[1]["alias_parts"], self.plan[:1])
