"""Exercise the SIMPLE RAG fetch/ordering boundary with no DB or model."""
import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID


def load_search():
    source = Path(__file__).resolve().parent / 'chat_pipeline/step/search_dataset_step/impl/base_search_dataset_step.py'
    spec = importlib.util.spec_from_file_location('base_search_dataset_step_under_test', source)
    module = importlib.util.module_from_spec(spec)
    dependencies = {
        'application.chat_pipeline.I_base_chat_pipeline': SimpleNamespace(ParagraphPipelineModel=object),
        'application.chat_pipeline.step.search_dataset_step.i_search_dataset_step':
            SimpleNamespace(ISearchDatasetStep=object),
        'common.config.embedding_config': SimpleNamespace(VectorStore=None, ModelManage=None),
        'common.constants.permission_constants': SimpleNamespace(RoleConstants=None),
        'common.database_model_manage.database_model_manage': SimpleNamespace(DatabaseModelManage=None),
        'common.db.search': SimpleNamespace(native_search=Mock()),
        'common.utils.common': SimpleNamespace(get_file_content=Mock()),
        'knowledge.models': SimpleNamespace(Paragraph=None, Knowledge=None, SearchMode=None),
        'kline.conf': SimpleNamespace(PROJECT_DIR='.'),
        'models_provider.tools': SimpleNamespace(get_model=None, get_model_by_id=None, get_model_default_params=None),
    }
    with patch.dict('sys.modules', dependencies):
        spec.loader.exec_module(module)
    module.QuerySet = Mock()
    return module


class SearchParagraphOrderTests(unittest.TestCase):
    def setUp(self):
        self.module = load_search()
        self.vector = Mock()
        self.fetch = self.module.BaseSearchDatasetStep.list_paragraph
        self.hits = [
            {'paragraph_id': str(UUID(int=i)), 'comprehensive_score': score}
            for i, score in [(3, 0.95), (1, 0.95), (2, 0.7)]
        ]
        # SQL id__in does not preserve vector rank. Its UUID values may arrive as UUIDs or strings.
        self.rows = [{'id': UUID(int=i), 'hit_handling_method': 'optimization'} for i in [2, 1, 3]]
        self.module.native_search.return_value = self.rows

    def test_preserves_retrieval_order_including_ties(self):
        rows = self.fetch(self.hits, self.vector)
        self.assertEqual([str(row['id']) for row in rows], [hit['paragraph_id'] for hit in self.hits])
        self.vector.delete_by_paragraph_id.assert_not_called()

    def test_only_removes_stale_reference_when_one_row_is_absent(self):
        self.module.native_search.return_value = self.rows[1:]
        rows = self.fetch(self.hits, self.vector)
        self.assertEqual([str(row['id']) for row in rows], [hit['paragraph_id'] for hit in self.hits[:2]])
        self.vector.delete_by_paragraph_id.assert_called_once_with(self.hits[2]['paragraph_id'])

    def test_explicit_direct_answer_still_wins(self):
        self.rows[0].update(hit_handling_method='directly_return', directly_return_similarity=0.65)
        self.assertEqual(self.fetch(self.hits, self.vector), [self.rows[0]])

    def test_same_id_in_two_representations_returns_one_row(self):
        hits = [*self.hits, {**self.hits[0], 'paragraph_id': UUID(int=3)}]
        rows = self.fetch(hits, self.vector)
        self.assertEqual([str(row['id']) for row in rows], [hit['paragraph_id'] for hit in self.hits])
        self.vector.delete_by_paragraph_id.assert_not_called()

    def test_direct_answer_prefers_highest_ranked_match(self):
        for row in self.rows:
            row.update(hit_handling_method='directly_return', directly_return_similarity=0.65)
        self.assertEqual(self.fetch(self.hits, self.vector), [self.rows[2]])

    def test_empty_search_skips_database(self):
        self.assertEqual(self.fetch([], self.vector), [])
        self.module.native_search.assert_not_called()


if __name__ == '__main__':
    unittest.main()
