"""Focused service checks; live upload, indexing, and recall are in scripts/verify_public_rag.py."""

from unittest import TestCase
from unittest.mock import patch

from knowledge.serializers import knowledge as service


class CreationDispatchTest(TestCase):
    def test_empty_base_skips_model_lookup_and_queue(self):
        result = {"document_count": 0, "document_list": []}
        with patch.object(service, "get_embedding_model_id_by_knowledge_id") as model, \
             patch.object(service.embedding_by_knowledge, "delay") as delay:
            self.assertIs(service.KnowledgeSerializer.Create.post_embedding_knowledge(result, "kb"), result)
            model.assert_not_called()
            delay.assert_not_called()

    def test_populated_base_enqueues_once(self):
        result = {"document_count": 1, "document_list": [object()]}
        with patch.object(service, "get_embedding_model_id_by_knowledge_id", return_value="local") as model, \
             patch.object(service.embedding_by_knowledge, "delay") as delay:
            self.assertIs(service.KnowledgeSerializer.Create.post_embedding_knowledge(result, "kb"), result)
            model.assert_called_once_with("kb")
            delay.assert_called_once_with("kb", "local")


class HitOrderTest(TestCase):
    def test_rehydrates_in_vector_order_even_if_rows_arrive_unordered(self):
        from types import SimpleNamespace

        request = SimpleNamespace(
            is_valid=lambda: None,
            data={"knowledge_id": "kb", "query_text": "NASA", "top_number": 3, "similarity": 0.1,
                  "search_mode": "embedding"},
        )
        order = [
            {"paragraph_id": "b", "similarity": 0.8, "comprehensive_score": 0.9},
            {"paragraph_id": "removed", "similarity": 0.7, "comprehensive_score": 0.7},
            {"paragraph_id": "a", "similarity": 0.4, "comprehensive_score": 0.6},
        ]
        with patch.object(service, "QuerySet") as query, \
             patch.object(service.VectorStore, "get_embedding_vector") as store, \
             patch.object(service, "get_embedding_model_by_knowledge_id"), \
             patch.object(service, "list_paragraph", return_value=[{"id": "a"}, {"id": "b"}]):
            query.return_value.filter.return_value = []
            store.return_value.hit_test.return_value = order
            hits = service.KnowledgeSerializer.HitTest.hit_test(request)
            self.assertEqual([(h["id"], h["similarity"], h["comprehensive_score"]) for h in hits],
                             [("b", 0.8, 0.9), ("a", 0.4, 0.6)])


class ParagraphReindexTest(TestCase):
    def test_edited_content_reindexed_even_when_active_flag_is_supplied(self):
        from knowledge.serializers import paragraph as paragraphs

        p = {"id": "para"}
        with patch.object(paragraphs, "get_embedding_model_id_by_knowledge_id", return_value="local"), \
             patch.object(paragraphs, "embedding_by_paragraph") as embed, \
             patch.object(paragraphs, "enable_embedding_by_paragraph") as enable, \
             patch.object(paragraphs, "disable_embedding_by_paragraph") as disable:
            callback = paragraphs.ParagraphSerializers.Operate.post_embedding
            self.assertIs(callback(p, {"is_active": False}, "kb"), p)
            self.assertIs(callback(p, {"is_active": True}, "kb"), p)
            embed.assert_not_called()
            self.assertIs(callback(p, {"content": "new", "is_active": True}, "kb"), p)
            self.assertIs(callback(p, {"content": "next", "is_active": False}, "kb"), p)
            enable.assert_called_once_with("para")
            disable.assert_called_once_with("para")
            self.assertEqual(embed.call_count, 2)
            embed.assert_called_with("para", "local")
