"""Publish validation for application graphs. No DB, task queues or model."""
import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


def group_by(rows, key):
    result = {}
    for row in rows:
        result.setdefault(key(row), []).append(row)
    return result


def load_flow():
    source = Path(__file__).parent / 'flow/common.py'
    spec = importlib.util.spec_from_file_location('publication_validation_under_test', source)
    module = importlib.util.module_from_spec(spec)
    dependencies = {
        'common.exception.app_exception': SimpleNamespace(AppApiException=ValueError),
        'common.utils.common': SimpleNamespace(group_by=group_by),
        'models_provider.models': SimpleNamespace(Model=None),
        'models_provider.tools': SimpleNamespace(get_model_credential=None),
        'tools.models.tool': SimpleNamespace(Tool=None),
    }
    with patch.dict('sys.modules', dependencies):
        spec.loader.exec_module(module)
    module._ = lambda text: text
    return module


def node(key, kind):
    data = {'branch': [{'id': 'yes', 'type': 'IF'}, {'id': 'no', 'type': 'ELSE'}]} if kind == 'condition-node' else {}
    return {'type': kind, 'id': key, 'x': 0, 'y': 0, 'properties': {'stepName': key, 'node_data': data}}


def edge(start, end, branch=''):
    return {'type': 'app-edge', 'id': start + branch + end, 'sourceNodeId': start, 'targetNodeId': end,
            'sourceAnchorId': start + ('_' + branch if branch else '') + '_right'}


class WorkflowPublishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_flow()

    def setUp(self):
        self.nodes = [node('base-node', 'base-node'), node('start-node', 'start-node'),
                      node('route', 'condition-node'), node('answer', 'reply-node'), node('fallback', 'reply-node')]
        self.edges = [edge('start-node', 'route'), edge('route', 'answer', 'yes'), edge('route', 'fallback', 'no')]

    def graph(self):
        flow = self.module.Workflow.new_instance({'nodes': self.nodes, 'edges': self.edges})
        flow.is_valid_node_params = Mock()
        return flow

    def test_valid_and_reconverging_branches_are_checked_once(self):
        self.edges[2] = edge('route', 'answer', 'no')
        self.nodes.pop()
        graph = self.graph()
        graph.is_valid()
        visited = [call.args[0].id for call in graph.is_valid_node_params.call_args_list]
        self.assertCountEqual(visited, ['start-node', 'route', 'answer'])

    def test_unconnected_fallback_can_be_drafted_but_not_published(self):
        self.edges.pop()
        graph = self.graph()
        with self.assertRaisesRegex(ValueError, 'ELSE'):
            graph.is_valid()

    def test_branch_must_lead_to_a_real_node(self):
        self.nodes.pop()
        with self.assertRaises(ValueError):
            self.graph().is_valid()

    def test_nonterminal_search_after_start_needs_an_output(self):
        self.nodes = [*self.nodes[:2], node('search', 'search-knowledge-node')]
        self.edges = [edge('start-node', 'search')]
        with self.assertRaises(ValueError):
            self.graph().is_valid()

    def test_start_only_cannot_publish(self):
        self.edges.clear()
        self.nodes = self.nodes[:2]
        with self.assertRaises(ValueError):
            self.graph().is_valid()

    def test_complete_application_graph_accepts_modern_terminal(self):
        self.nodes[3] = node('answer', 'tool-workflow-lib-node')
        self.graph().is_valid()

    def test_removed_fallback_is_rejected_even_when_if_is_connected(self):
        self.nodes[2]['properties']['node_data']['branch'].pop()
        self.edges.pop()
        with self.assertRaisesRegex(ValueError, 'ELSE'):
            self.graph().is_valid()

    def test_invalid_connection_cycle_fails_without_recursion(self):
        self.edges.append(edge('answer', 'route'))
        with self.assertRaises(ValueError):
            self.graph().is_valid()

    def test_invalid_start_anchor_does_not_count_as_a_connection(self):
        self.edges[0]['sourceAnchorId'] = 'old_node_right'
        with self.assertRaises(ValueError):
            self.graph().is_valid()


if __name__ == '__main__':
    unittest.main()
