"""SIMPLE generation contract with an in-memory remote and no external traffic."""
import importlib.util
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from langchain_core.messages import AIMessage, AIMessageChunk


class PlainText:
    """Model text is already split; no parser, transport or credential is needed."""
    def __init__(self, *args):
        pass

    def get_reasoning_content(self, chunk):
        return {'content': chunk.content, 'reasoning_content': ''}

    def get_end_reasoning_content(self):
        return {'content': '', 'reasoning_content': ''}

    @staticmethod
    def _normalize_content(text):
        return text


def load_step():
    source = Path(__file__).parent / 'chat_pipeline/step/chat_step/impl/base_chat_step.py'
    spec = importlib.util.spec_from_file_location('simple_chat_generation_under_test', source)
    module = importlib.util.module_from_spec(spec)
    dependencies = {
        'application.chat_pipeline.I_base_chat_pipeline': SimpleNamespace(ParagraphPipelineModel=object),
        'application.chat_pipeline.pipeline_manage': SimpleNamespace(PipelineManage=object),
        'application.chat_pipeline.step.chat_step.i_chat_step': SimpleNamespace(IChatStep=object, PostResponseHandler=object),
        'application.flow.tools': SimpleNamespace(Reasoning=PlainText, get_tools=None, mcp_response_generator=None),
        'application.long_term_memory': SimpleNamespace(extract_long_term_memory=None),
        'application.models': Mock(),
        'common.exception.app_exception': SimpleNamespace(AppApiException=RuntimeError),
        'common.utils.logger': SimpleNamespace(kline_logger=Mock()),
        'common.utils.rsa_util': SimpleNamespace(rsa_long_decrypt=None),
        'common.utils.shared_resource_auth': SimpleNamespace(filter_authorized_ids=None, get_runtime_user_id=None),
        'common.utils.tool_code': SimpleNamespace(ToolExecutor=None),
        'langchain.chat_models.base': SimpleNamespace(BaseChatModel=object),
        'models_provider.tools': SimpleNamespace(get_model_instance_by_model_workspace_id=None),
        'tools.models': SimpleNamespace(Tool=None, ToolType=None),
    }
    with patch.dict('sys.modules', dependencies):
        spec.loader.exec_module(module)
    module._ = lambda text: text
    return module


class SimpleGenerationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_step()

    def setUp(self):
        self.step = self.module.BaseChatStep()
        self.step.context = {'start_time': time.time()}
        self.step.status, self.step.err_message = 200, ''
        self.handler = Mock()
        self.model = Mock()
        self.model.get_num_tokens_from_messages.return_value = 9
        self.model.get_num_tokens.return_value = 1
        self.manage = Mock(debug=True, context={'start_time': time.time(), 'message_tokens': 0, 'answer_tokens': 0})
        self.adapter = self.manage.get_base_to_response.return_value
        self.adapter.to_stream_chunk_response.side_effect = lambda *a: {'content': a[4], 'is_end': a[5], **a[-1]}

    def stream(self, chunks, is_ai_chat=True):
        return self.module.event_content(
            chunks, 'chat', 'record', [], self.handler, self.manage, self.step, self.model, [], 'question',
            is_ai_chat=is_ai_chat)

    def test_empty_heartbeat_then_text_has_one_final_frame(self):
        chunks = [AIMessageChunk(content=t) for t in ['', 'Mars', ' 2020', '']]
        frames = list(self.stream(chunks))
        self.assertEqual(''.join(f['content'] for f in frames), 'Mars 2020')
        self.assertEqual(sum(f['is_end'] for f in frames), 1)
        self.assertTrue(frames[-1]['is_end'] and frames[-1]['node_is_end'])
        self.assertEqual(self.handler.handler.call_args.args[4], 'Mars 2020')

    def test_broken_remote_stops_with_safe_error_after_partial_output(self):
        def unavailable():
            yield AIMessageChunk(content='Partial')
            raise ConnectionError('fixture remote unavailable: 503')
        frames = list(self.stream(unavailable()))
        self.assertTrue(frames[-1]['is_end'] and frames[-1]['node_is_end'])
        self.assertEqual(frames[-1]['code'], 500)
        self.assertEqual(sum(f['is_end'] for f in frames), 1)
        self.assertNotIn('fixture remote', repr(frames))
        self.assertEqual(self.step.status, 500)
        self.handler.handler.assert_called_once()
        self.assertEqual(self.handler.handler.call_args.args[4], ''.join(f['content'] for f in frames))

    def test_whitespace_only_output_is_explicit_failure(self):
        frames = list(self.stream([AIMessageChunk(content='  ')]))
        self.assertEqual(frames[-1].get('code'), 500)
        self.assertTrue(frames[-1]['content'].strip() and frames[-1]['is_end'])
        self.assertEqual(self.step.status, 500)

    def test_close_does_not_yield_or_persist_twice(self):
        generator = self.stream([AIMessageChunk(content='partial')])
        next(generator)
        generator.close()
        self.assertLessEqual(self.handler.handler.call_count, 1)

    def test_close_on_last_frame_does_not_repeat_history(self):
        generator = self.stream([AIMessageChunk(content='done')])
        for frame in generator:
            if frame['is_end']:
                generator.close()
                break
        self.handler.handler.assert_called_once()

    def test_empty_context_designated_answer_does_not_call_model(self):
        params = {'message_list': [], 'chat_model': self.model, 'paragraph_list': [],
                  'problem_text': 'unrelated', 'no_references_setting': {'status': 'designated_answer', 'value': 'N/A'}}
        chunks, is_ai = self.step.get_stream_result(**params)
        self.assertFalse(is_ai)
        frames = list(self.stream(chunks, is_ai))
        self.assertEqual(''.join(f.get('content') for f in frames), 'N/A')
        self.assertTrue(frames[-1]['is_end'])
        answer, is_ai = self.step.get_block_result(**params)
        self.assertFalse(is_ai)
        self.assertEqual(answer.content, 'N/A')
        self.assertFalse(self.model.mock_calls)

    def test_empty_block_is_not_http_200_success(self):
        self.step.get_block_result = Mock(return_value=(AIMessage(content=''), True))
        self.step.execute_block([], 'chat', 'question', self.handler, self.model, [], self.manage, model_setting={})
        result = self.adapter.to_block_response.call_args
        self.assertEqual(result.kwargs.get('_status'), 500)
        self.assertTrue(result.args[2].strip())
        self.assertEqual(self.step.status, 500)

    def test_unavailable_block_does_not_echo_remote(self):
        self.step.get_block_result = Mock(side_effect=ConnectionError('fixture unavailable'))
        self.step.execute_block([], 'chat', 'question', self.handler, self.model, [], self.manage, model_setting={})
        result = self.adapter.to_block_response.call_args
        self.assertEqual(result.kwargs.get('_status'), 500)
        self.assertNotIn('fixture unavailable', result.args[2])
        self.assertEqual(self.step.status, 500)


if __name__ == '__main__':
    unittest.main()
