"""Offline checks for the opt-in cross-language recall lane; no application or DB startup."""
import unittest

from knowledge.vector import retrieval_aliases
from knowledge.vector.retrieval_aliases import match_alias, select_hits, validate_aliases


class RetrievalAliasTest(unittest.TestCase):
    rules = [{"entity": ["H.265", "高效视频编码", "HEVC"], "topic": ["approval", "批准"]}]
    query = "高效视频编码的批准日期和费用？"

    def test_retains_all_qualifiers(self):
        alias = match_alias(self.query, self.rules)
        self.assertEqual(alias.query, "H.265的approval日期和费用？")
        self.assertEqual(match_alias("HEVC 的 approval 日期", self.rules).query, "H.265 的 approval 日期")

    def test_rejects_ambiguous_or_invalid_rules(self):
        for rules in [
            {}, [None], self.rules * 33,
            [{"entity": ["H.265"], "topic": ["H.265", "批准"]}],
            [{"entity": ["H.265", "HEVC"], "topic": ["\n"]}],
            self.rules + [{"entity": ["H.266", "HEVC"], "topic": ["approval", "批准"]}],
        ]:
            with self.subTest(rules=rules):
                with self.assertRaises(ValueError):
                    validate_aliases(rules)
                self.assertIsNone(match_alias(self.query, rules))

    def test_no_default_expansion(self):
        for rules in (None, [], {}):
            self.assertIsNone(match_alias(self.query, rules))
        for q in ("HEVC 的收费？", "H.265 approval", "H.266 的批准", "哪些项目批准了？"):
            self.assertIsNone(match_alias(q, self.rules))

    def test_identifier_boundaries_case_and_topic(self):
        for name in ("H.265.1", "H.2650", "XH.265", "H.265-X", "HEVC2", "hevc", "HEVC_2"):
            self.assertIsNone(match_alias(name + "的批准日期", self.rules))
        for name in ("H.265", "HEVC"):
            self.assertTrue(match_alias(name + "的批准日期", self.rules))
        other = {"entity": ["H.266", "VVC"], "topic": ["approval", "批准"]}
        self.assertIsNone(match_alias("HEVC 和 VVC 的批准日期", self.rules + [other]))

    def test_bounded_rescue_without_score_inflation(self):
        match = match_alias(self.query, self.rules)
        rows = [{"paragraph_id": str(i), "similarity": s, "comprehensive_score": s}
                for i, s in enumerate([0.9, 0.81, 0.77, 0.53435, 0.53])]
        plans = {r["paragraph_id"]: ("kb", match) for r in rows}
        source = {
            "0": ("kb", "H.2650", "approval"),
            "1": ("kb", "H.265", "https://sample.invalid/approval"),
            "2": ("kb", "H.265.1", "approval"),
            "3": ("kb", "H.265", "The approval was in 2015."),
            "4": ("kb", "H.265", "The approval was earlier."),
        }
        actual = select_hits(rows, plans, source, 3)
        self.assertEqual(actual[:2], rows[:2])
        self.assertEqual(actual[2], {**rows[3], "alias_match": True, "alias_query": match.query})
        self.assertNotIn("alias_match", rows[3])
        self.assertEqual(select_hits(rows, {}, source, 3), rows[:3])
        self.assertEqual(select_hits(rows[:3], plans, source, 3), rows[:3])
        self.assertEqual(select_hits(rows, plans, source, 1), rows[:1])
        source["1"] = source["3"]
        current = select_hits(rows, plans, source, 3)
        self.assertEqual([r["paragraph_id"] for r in current], ["0", "1", "2"])
        self.assertTrue(current[1]["alias_match"])

    def test_reuses_neighbours_already_in_the_ann_pool(self):
        rows = [{"paragraph_id": str(i)} for i in range(32)]
        match = match_alias(self.query, self.rules)
        plans = {r["paragraph_id"]: ("kb", match) for r in rows}
        for rank in (11, 12, 13, 15, 20, 30):
            source = {str(rank - 1): ("kb", "H.265", "approval")}
            actual = select_hits(rows, plans, source, 3)
            self.assertEqual(actual[:2], rows[:2])
            self.assertEqual(actual[2]["paragraph_id"], str(rank - 1))

    def test_removed_cross_kb_or_outside_the_window(self):
        rows = [{"paragraph_id": str(i)} for i in range(33)]
        match = match_alias(self.query, self.rules)
        plans = {r["paragraph_id"]: ("kb", match) for r in rows}
        source = {"3": ("other", "H.265", "approval")}
        for top, pos in ((2, 20), (3, 30), (4, 32), (20, 32)):
            excluded = {**source, str(pos): ("kb", "H.265", "approval")}
            self.assertEqual(select_hits(rows, plans, excluded, top), rows[:top])


class BlendAliasTests(unittest.TestCase):
    rules = [{"entity": ["Relay 7", "中继七号"], "topic": ["handover", "交接"]}]
    query = "中继七号交接日期是哪天？"

    @staticmethod
    def row(pid, score):
        return {"paragraph_id": str(pid), "similarity": score, "comprehensive_score": score}

    def setUp(self):
        self.rows = [self.row("start", .658), self.row("pass", .631), self.row("target", .540)]
        self.sources = {"start": ("kb", "Relay 7", "Launch date 2021-01-02."),
                        "pass": ("kb", "Relay 7", "First pass 2021-03-04."),
                        "target": ("kb", "Relay 7", "Final handover 2022-01-02.")}

    def retrieve(self, rows, lexical, top):
        plan = match_alias(self.query, self.rules)
        candidates = retrieval_aliases.blend_candidates(rows, lexical, top)
        plans = {r["paragraph_id"]: ("kb", plan) for r in candidates}
        return select_hits(rows, plans, self.sources, top, blend_candidates=candidates)

    def test_valid_pair_leads_even_for_top_one_without_changing_scores(self):
        for top in (1, 2, 3):
            for lexical in ([], [self.rows[-1]]):
                hits = self.retrieve(self.rows, lexical, top)
                self.assertEqual(hits, [{**self.rows[-1], "alias_match": True,
                                         "alias_pair": ("Relay 7", "handover"),
                                         "alias_query": "Relay 7 handover日期是哪天？"}, *self.rows[:top - 1]])
        self.assertNotIn("alias_match", self.rows[-1])

    def test_rescues_lexical_only_paragraph_beyond_the_ann_window(self):
        for top in (1, 2, 3, 20):
            rows = [self.row(n, .8) for n in range(40)]
            found = self.retrieve(rows, self.rows[-1:], top)
            self.assertEqual(found[0]["paragraph_id"], "target")
            self.assertEqual(found[1:], rows[:top - 1])
            pool = retrieval_aliases.blend_candidates(rows, self.rows[-1:], top)
            self.assertLessEqual(len(pool), min(10 * top, 32))

    def test_never_promote_a_lexical_hit_without_same_source_literal_verification(self):
        base, lexical = self.rows[:2], self.rows[-1:]
        for source in (("other", "Relay 7", "handover"), ("kb", "Relay 70", "handover"),
                       ("kb", "Relay 7", "https://example.invalid/handover"),
                       ("kb", "Relay 7", "launch date"), ("kb", "Relay 7-X", "handover"), None):
            if source is None:
                del self.sources["target"]
            else:
                self.sources["target"] = source
            self.assertEqual(self.retrieve(base, lexical, 3), [])
        self.assertEqual(self.retrieve(base, [], 3), [])

    def test_verified_miss_only_suppresses_the_planned_kb_in_blend(self):
        plan = match_alias(self.query, self.rules)
        other = self.row("other", .55)
        rows = [*self.rows[:2], other]
        plans = {r["paragraph_id"]: ("kb", plan) for r in self.rows}
        for top in (1, 3):
            self.assertEqual(select_hits(rows, plans, self.sources, top, blend_candidates=rows), [other])
            self.assertEqual(select_hits(rows, plans, self.sources, top), rows[:top])
            self.assertEqual(select_hits(rows, {}, self.sources, top, blend_candidates=rows), rows[:top])
        plans["other"] = ("second", plan)
        self.assertEqual(select_hits(rows, plans, self.sources, 3, blend_candidates=rows), [])
        self.sources["other"] = ("second", "Relay 7", "handover")
        result = select_hits(rows, plans, self.sources, 3, blend_candidates=rows)
        self.assertEqual([r["paragraph_id"] for r in result], ["other"])

    def test_duplicate_vectors_and_multiple_kbs_cannot_consume_the_whole_window(self):
        rows = [self.row(i, .7) for i in range(32)]
        lexical = [self.row(i, .5) for i in range(60, 92)]
        pool = retrieval_aliases.blend_candidates(rows, lexical, 20)
        self.assertEqual(len(pool), 32)
        self.assertEqual(pool[:20], rows[:20])
        self.assertEqual(len(retrieval_aliases.blend_candidates(rows[:2], rows[:2], 2)), 2)
        hits = self.retrieve(self.rows, [self.row("target", .4)], 3)
        self.assertEqual(hits[0]["similarity"], .54)
        self.assertEqual(len({r["paragraph_id"] for r in hits}), 3)
