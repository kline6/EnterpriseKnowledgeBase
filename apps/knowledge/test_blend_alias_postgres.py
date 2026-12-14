"""Django test database only: exercise the actual pgvector SQL and its plan, without a model service."""
import json
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.contrib.postgres.search import SearchVector
from django.db import connection
from django.db.models import Value
from django.test import TestCase

from knowledge.models import Document, Embedding, Knowledge, KnowledgeFolder, Paragraph, SearchMode, SourceType
from knowledge.vector import pg_vector
from knowledge.vector.retrieval_aliases import META_KEY
from models_provider.models import Model


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL with pgvector")
class BlendAliasPostgresTests(TestCase):
    question = "中继七号何时交接？"

    @classmethod
    def setUpTestData(cls):
        folder = KnowledgeFolder.objects.create(id=str(uuid4()), name="alias probe")
        model = Model.objects.create(name=str(uuid4()), model_type="EMBEDDING", provider="fixture",
                                     model_name="fixed", credential="")
        rules = [{"entity": ["Relay 7", "中继七号"], "topic": ["handover", "交接"]}]
        cls.kb = Knowledge.objects.create(folder=folder, name="test", embedding_model=model, meta={META_KEY: rules})
        other = Knowledge.objects.create(folder=folder, name="other", embedding_model=model)
        cls.doc = Document.objects.create(knowledge=cls.kb, name="handover", char_length=40)
        unrelated = Document.objects.create(knowledge=cls.kb, name="other event", char_length=40)
        outside = Document.objects.create(knowledge=other, name="outside", char_length=40)

        def add(doc, text, vector):
            p = Paragraph.objects.create(knowledge=doc.knowledge, document=doc, content=text)
            Embedding.objects.create(
                id=str(uuid4()), source_id=str(p.pk), source_type=SourceType.PARAGRAPH,
                knowledge=doc.knowledge, document=doc, paragraph=p, embedding=list(map(float, vector)),
                search_vector=SearchVector(Value(pg_vector.to_ts_vector(text)), config="simple"),
            )
            return str(p.pk)

        text = "Relay 7 handover was on 2021-02-03."
        cls.target = add(cls.doc, text, [.6, .8, 0])
        add(outside, text, [1, 0, 0])
        # All twelve nearest neighbours are wrong, including the entire Top1 ANN pool.
        cls.noise = {add(unrelated, "Relay 7 launch was on 2020-02-03.", [1, 0, 0]) for _ in range(12)}
        cls.other_doc = str(unrelated.pk)

    def query(self, *, mode=SearchMode.blend, threshold=.1, docs=None, exclude=None, skip=None):
        return pg_vector.PGVector().query(
            self.question, [1., 0., 0.], [str(self.kb.pk)], docs, exclude, skip, True, 1, threshold, mode,
        )

    def test_independent_candidate_preserves_score_and_budget(self):
        with patch.object(pg_vector, "select_list", wraps=pg_vector.select_list) as sql_call:
            hit, = self.query()
        self.assertEqual(str(hit["paragraph_id"]), self.target)
        self.assertAlmostEqual(hit["similarity"], .6, places=5)
        self.assertAlmostEqual(hit["comprehensive_score"], .6, places=5)
        self.assertNotIn("lexical_candidate", hit)
        sql, params = sql_call.call_args.args
        with connection.cursor() as cursor:
            cursor.execute("EXPLAIN (ANALYZE, FORMAT JSON) " + sql, params)
            result = cursor.fetchone()[0]
        if isinstance(result, str):
            result = json.loads(result)
        root = result[0]["Plan"]
        self.assertLessEqual(root["Actual Rows"], 10)
        self.assertGreaterEqual(root["Actual Rows"], 2)
        self.assertEqual(self.query(threshold=.65), [])

    def test_lexical_and_ann_lanes_share_all_scope_filters(self):
        for filters in ({"docs": [self.other_doc]}, {"exclude": [str(self.doc.pk)]}, {"skip": [self.target]}):
            self.assertEqual(self.query(**filters), [])
        Document.objects.filter(pk=self.doc.pk).update(is_active=False)
        self.assertEqual(self.query(), [])

    def test_explicit_vector_and_unconfigured_blend_keep_their_top_hit(self):
        self.assertIn(str(self.query(mode=SearchMode.embedding)[0]["paragraph_id"]), self.noise)
        Knowledge.objects.filter(pk=self.kb.pk).update(meta={})
        self.assertIn(str(self.query()[0]["paragraph_id"]), self.noise)
