"""Offline tests for safe partial edits and prompt budgeting in SIMPLE apps.

Use only the isolated methods, not production settings, tasks, connections or secrets.
"""
import ast
import importlib.util
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Dict
from unittest.mock import Mock, patch
from uuid import UUID

from langchain_core.messages import AIMessage, HumanMessage

APP = Path(__file__).resolve().parents[1] / 'apps' / 'application'


def uid(number):
    return str(UUID(int=number))


def edit_methods():
    """Load the real two methods without importing the live ORM or its task workers."""
    path = APP / 'serializers/application.py'
    tree = ast.parse(path.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ApplicationOperateSerializer')
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef)
               and n.name in {'edit', 'get_application_knowledge_mapping'}]
    for node in methods:
        node.decorator_list = []
    scope = dict(Dict=Dict, Application=object(), Model=object(), ResourceMapping=SimpleNamespace,
                 ApplicationTypeChoices=SimpleNamespace(SIMPLE='SIMPLE'), validate_bound_tool_permissions=Mock(),
                 schedule_extract_long_term_memory=Mock(), ApplicationEditSerializer=Mock(),
                 QuerySet=Mock(), update_resource_mapping_by_application=Mock(), AppApiException=ValueError,
                 _=lambda text: text)
    exec(compile(ast.Module(body=methods, type_ignores=[]), str(path), 'exec'), scope)
    return SimpleNamespace(**scope)


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.module = edit_methods()
        self.models = dict(model_id=uid(10), stt_model_id=uid(11), tts_model_id=uid(12), long_term_model_id=uid(13))
        self.app = SimpleNamespace(type='SIMPLE', workspace_id='default', save=Mock(), long_term_enable=False,
                                   long_term_trigger_type='', long_term_trigger_setting={}, **self.models)
        self.wrapper = SimpleNamespace(data={'application_id': uid(1)}, is_valid=Mock(), one=Mock(),
                                       list_knowledge=Mock(return_value=[{'id': uid(2)}]),
                                       get_application_knowledge_mapping=self.module.get_application_knowledge_mapping)
        query = self.module.QuerySet.return_value
        query.get.return_value = self.app
        links = [SimpleNamespace(target_id=uid(i)) for i in (2, 3)]
        query.filter.return_value.exclude.side_effect = lambda target_id__in: [
            entry for entry in links if entry.target_id not in target_id__in]

    def check_update(self, body, links):
        self.module.edit(self.wrapper, body.copy())
        for key, original in self.models.items():
            self.assertEqual(getattr(self.app, key), body.get(key, original) or None)
        self.app.save.assert_called_once()
        self.module.update_resource_mapping_by_application.assert_called_once()
        _, changed = self.module.update_resource_mapping_by_application.call_args.args
        self.assertEqual({r.target_id for r in changed}, {uid(i) for i in links})
        self.module.validate_bound_tool_permissions.assert_called_once()

    def test_omission_keeps_all_model_and_knowledge_links(self):
        self.check_update({'desc': 'metadata'}, [2, 3])
        self.assertEqual(self.app.desc, 'metadata')
        self.wrapper.list_knowledge.assert_not_called()

    def test_explicit_clear_only_removes_selected_bindings(self):
        self.check_update({'model_id': None, 'knowledge_id_list': []}, [3])

    def test_explicit_replacement_keeps_other_bindings(self):
        self.check_update({'model_id': uid(20), 'knowledge_id_list': [uid(2)]}, [2, 3])

    def test_blank_model_id_clears_instead_of_assigning_empty_uuid(self):
        self.check_update({'model_id': ''}, [2, 3])

    def test_unavailable_model_rejects_edit_before_save(self):
        self.module.QuerySet.return_value.filter.return_value.exists.return_value = False
        with self.assertRaisesRegex(ValueError, 'Model does not exist'):
            self.module.edit(self.wrapper, {'model_id': uid(9)})
        self.app.save.assert_not_called()


class CreationDefaults(unittest.TestCase):
    """Check the real constructors against the two production non-null string columns."""
    @classmethod
    def setUpClass(cls):
        path = APP / 'serializers/application.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        create = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ApplicationCreateSerializer')
        cls.constructors = {}
        for request in ('SimplateRequest', 'WorkflowRequest'):
            node = next(n for n in create.body if isinstance(n, ast.ClassDef) and n.name == request)
            fields = [n for n in node.body if isinstance(n, ast.Assign) and n.targets[0].id in ('desc', 'prologue')]
            for field in fields:
                attrs = {kw.arg: kw.value.value for kw in field.value.keywords if isinstance(kw.value, ast.Constant)}
                if attrs['required'] or not attrs['allow_null']:
                    raise AssertionError('Unexpected public creation contract')
            method = next(n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == 'to_application_model')
            method.decorator_list = []
            scope = dict(Dict=Dict, Application=SimpleNamespace, uuid=SimpleNamespace(uuid7=lambda: uid(1)),
                         ApplicationTypeChoices=SimpleNamespace(SIMPLE='SIMPLE', WORK_FLOW='WORK_FLOW'))
            exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), 'exec'), scope)
            cls.constructors[request] = scope['to_application_model']

    def check_values(self, request):
        import sqlite3

        conn = sqlite3.connect(':memory:')
        self.addCleanup(conn.close)
        conn.execute("CREATE TABLE app (description TEXT NOT NULL DEFAULT '', prologue TEXT NOT NULL DEFAULT '')")
        for values in ({}, {'desc': 'Only description'}, {'desc': 'Only description', 'prologue': None},
                       {'desc': None, 'prologue': None}, {'desc': '', 'prologue': ''},
                       {'desc': 'Description', 'prologue': 'Welcome'}):
            with self.subTest(kind=request, values=values):
                base = {'id': 'base-node', 'properties': {'node_data': {}}}
                data = {'name': 'synthetic', 'work_flow': {'nodes': [base], 'edges': []}, **values}
                app = self.constructors[request](uid(2), 'default', data)
                conn.execute('INSERT INTO app VALUES (?,?)', (app.desc, app.prologue))
                self.assertEqual(app.desc, values.get('desc') or '')
                published = base['properties']['node_data'] if request == 'WorkflowRequest' else vars(app)
                conn.execute('INSERT INTO app VALUES (?,?)', (published['desc'], published['prologue']))
                self.assertEqual(published['prologue'], values.get('prologue') or '')
                self.assertEqual(published['desc'], app.desc)

    def test_optional_fields_on_simple_create(self):
        self.check_values('SimplateRequest')

    def test_optional_fields_on_workflow_create(self):
        self.check_values('WorkflowRequest')


class PromptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = APP / 'chat_pipeline/step/generate_human_message_step/impl/base_generate_human_message_step.py'
        spec = importlib.util.spec_from_file_location('qa_prompt_budget', path)
        module = importlib.util.module_from_spec(spec)
        dependencies = {
            'application.chat_pipeline.I_base_chat_pipeline': SimpleNamespace(ParagraphPipelineModel=object),
            'application.chat_pipeline.step.generate_human_message_step.i_generate_human_message_step':
                SimpleNamespace(IGenerateHumanMessageStep=object),
            'application.models': SimpleNamespace(ChatRecord=object),
            'common.utils.common': SimpleNamespace(flat_map=lambda turns: [msg for pair in turns for msg in pair]),
        }
        with patch.dict('sys.modules', dependencies):
            spec.loader.exec_module(module)
        cls.step = module.BaseGenerateHumanMessageStep()

    def generate(self, cap, history=(), turns=0):
        texts = ['A' * 2499, 'MER-A: Gusev Crater', '火' * 2499, 'outside']
        rows = [SimpleNamespace(title='', content=text) for text in texts]
        return self.step.execute('Where?', rows, history, turns, cap, '{data}\n{question}', system='QA')

    def test_long_prompt_middle_fact_survives_and_tail_is_bounded(self):
        request = self.generate(3000)[-1].content
        chunks = re.findall(r'<data>(.*?)</data>', request)
        self.assertEqual(sum(map(len, chunks)), 3000)
        self.assertEqual(chunks[1], ':MER-A: Gusev Crater')
        self.assertNotIn('outside', request)
        self.assertTrue(request.endswith('Where?'))

    def test_budget_can_hide_lower_ranked_evidence(self):
        request = self.generate(2400)[-1].content
        self.assertNotIn('Gusev Crater', request)
        self.assertTrue(request.endswith('Where?'))

    def test_latest_pair_only_and_fresh_turn_do_not_mix(self):
        turns = [SimpleNamespace(get_human_message=Mock(return_value=HumanMessage(content='Q' + i)),
                                 get_ai_message=Mock(return_value=AIMessage(content='A' + i))) for i in ('1', '2')]
        current = self.generate(3000, turns, 1)
        fresh = self.generate(3000)
        self.assertEqual([msg.content for msg in current[:-1]], ['QA', 'Q2', 'A2'])
        self.assertEqual([msg.content for msg in fresh[:-1]], ['QA'])
        self.assertEqual(current[-1].content, fresh[-1].content)


if __name__ == '__main__':
    unittest.main()
