"""Offline checks for entry points, without running Django, databases or actual services."""

import importlib.util
import io
import json
import os
import runpy
import shutil
import signal
import subprocess
import sys
import textwrap
import tomllib
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ROOT / 'apps/common/management/commands/services'


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PackagingPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lines = (ROOT / '.dockerignore').read_text(encoding='utf-8').splitlines()
        cls.rules = [line.strip() for line in lines if line.strip() and not line.startswith('#')]

    def test_image_titles(self):
        titles = {
            'Dockerfile': 'Kline',
            'Dockerfile-base': 'Kline runtime base',
            'Dockerfile-vector-model': 'Kline vector model bundle',
        }
        for filename, title in titles.items():
            text = (ROOT / 'installer' / filename).read_text(encoding='utf-8')
            self.assertIn(f'LABEL org.opencontainers.image.title="{title}"', text.rsplit('\nFROM ', 1)[-1])

    def test_silk_runtime_is_hash_pinned_for_all_target_platforms(self):
        dependencies = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']['dependencies']
        locked = (ROOT / 'installer/requirements-silk.txt').read_text(encoding='utf-8').replace('\\\n', ' ')
        expected = {'pilk-nogil==0.4.3': 3, 'typing-extensions==4.16.0': 1}
        for line in locked.splitlines():
            if not line.strip() or line.startswith('#'):
                continue
            name, *hashes = line.split()
            self.assertIn(name, dependencies)
            self.assertEqual(len(set(hashes)), expected.pop(name))
            for digest in hashes:
                self.assertRegex(digest, r'^--hash=sha256:[0-9a-f]{64}$')
        self.assertFalse(expected)
        image = (ROOT / 'installer/Dockerfile').read_text(encoding='utf-8')
        verify = '--require-hashes --only-binary :all: -r installer/requirements-silk.txt'
        self.assertLess(image.index(verify), image.index('-r pyproject.toml -r installer/requirements-silk.txt'))

    def test_local_artifacts_are_not_build_inputs(self):
        required = {
            'data/', 'tmp/', 'apps/static/', 'apps/xpack/', '**/*.whl', 'ui/node_modules/', 'ui/dist/',
            '**/.env', '**/.env.*', '!ui/env/.env', '!ui/env/.env.chat',
        }
        self.assertFalse(required.difference(self.rules))
        self.assertEqual([rule for rule in self.rules if 'xpack' in rule], ['apps/xpack/'])
        self.assertEqual([rule for rule in self.rules if rule.startswith('!') and not rule.startswith('!docs/')], [
            '!ui/env/.env', '!ui/env/.env.chat',
        ])

    def test_only_public_notice_is_included_from_release_evidence(self):
        self.assertEqual([rule for rule in self.rules if rule.lstrip('!').startswith('docs/')], [
            'docs/*', '!docs/release/', 'docs/release/*', '!docs/release/THIRD_PARTY_NOTICES.txt',
        ])
        for filename in ('LICENSE', 'NOTICE'):
            self.assertNotIn(filename, self.rules)
            self.assertTrue((ROOT / filename).stat().st_size)


@unittest.skipUnless(shutil.which('docker'), 'Docker CLI required to resolve the Bake graph')
class LocalBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if subprocess.run(['docker', 'buildx', 'version'], capture_output=True, timeout=15).returncode:
            raise unittest.SkipTest('Docker Buildx plugin not installed')

    def bake(self, *args):
        # Ask Buildx itself to resolve the graph without building, pulling or running anything.
        result = subprocess.run(
            ['docker', 'buildx', 'bake', '--print', '--load', *args], cwd=ROOT,
            capture_output=True, text=True, encoding='utf-8', timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_default_build_consumes_both_local_targets(self):
        plan = self.bake()
        self.assertEqual(plan['group']['default']['targets'], ['kline'])
        targets = plan['target']
        self.assertEqual(targets['kline']['tags'], ['kline/kline:latest'])
        for name, filename in (
            ('vector-model', 'Dockerfile-vector-model'),
            ('runtime-base', 'Dockerfile-base'),
            ('kline', 'Dockerfile'),
        ):
            self.assertEqual(targets[name]['context'], '.')
            self.assertEqual(targets[name]['dockerfile'], 'installer/' + filename)
            self.assertTrue((ROOT / targets[name]['dockerfile']).is_file())
        for name, arg, parent in (
            ('runtime-base', 'VECTOR_MODEL_IMAGE', 'vector-model'),
            ('kline', 'BASE_IMAGE', 'runtime-base'),
        ):
            target = targets[name]
            self.assertEqual(target['contexts'][target['args'][arg]], 'target:' + parent)
            recipe = (ROOT / target['dockerfile']).read_text(encoding='utf-8')
            self.assertIn(['FROM', '${' + arg + '}'], [line.split()[:2] for line in recipe.splitlines()])

    def test_acceptance_tag_replaces_latest(self):
        tag = 'kline-acceptance:offline-test'
        plan = self.bake('--set', 'kline.tags=' + tag)
        self.assertEqual(plan['target']['kline']['tags'], [tag])


class CeleryStartupTests(unittest.TestCase):
    def test_heartbeat_does_not_mask_project_settings(self):
        # Import the real Celery and QueueOnce in a child: Django settings, task
        # registries and Kombu serializers are global. No worker or broker is contacted.
        probe = textwrap.dedent("""
            import os
            import sys
            import secrets
            from types import ModuleType
            from pathlib import Path

            from celery_once import QueueOnce
            from django.conf import settings as proxy

            sys.path.insert(0, str(Path.cwd() / 'apps'))
            os.environ['KLINE_SECRET_KEY'] = secrets.token_hex(32)
            os.environ['KLINE_TASK_EAGER'] = '0'
            project = ModuleType('kline.settings')
            project.INSTALLED_APPS = []
            project.CELERY_BROKER_URL = 'memory://'
            project.CELERY_RESULT_BACKEND = 'cache+memory://'
            project.CELERY_task_serializer = project.CELERY_result_serializer = 'hmac_signed_serializer'
            project.CELERY_accept_content = ['json', 'hmac_signed_serializer']
            project.CELERY_ONCE = {'backend': 'celery_once.backends.Redis', 'settings': {'default_timeout': 37}}
            proxy.configure(**{k: v for k, v in vars(project).items() if k.isupper()})
            sys.modules['kline'] = ModuleType('kline')
            sys.modules['kline'].settings = sys.modules['kline.settings'] = project
            sys.modules['xpack'] = None

            from ops import celery_app
            from celery.signals import heartbeat_sent

            conf = celery_app.conf
            assert 'ops.celery.heartbeat' in sys.modules and heartbeat_sent.receivers, 'heartbeat receiver missing'
            assert conf.broker_url == 'memory://' and conf.result_backend == 'cache+memory://'
            assert conf.ONCE == project.CELERY_ONCE
            assert conf.task_serializer == conf.result_serializer == 'hmac_signed_serializer'
            assert conf.accept_content == project.CELERY_accept_content
            assert not conf.task_always_eager
            task = QueueOnce()
            task.bind(celery_app)
            assert task.default_timeout == 37
        """)
        subprocess.run(
            [sys.executable, '-I', '-B', '-c', probe], cwd=ROOT, check=True, timeout=30,
            env={k: os.environ[k] for k in ('SYSTEMROOT', 'WINDIR', 'PATH') if k in os.environ},
        )


class StartCommandTests(unittest.TestCase):
    def run_cli(self, *args, fail_at=None):
        def command(name, *_, **__):
            if name == fail_at:
                raise RuntimeError(name)

        self.commands = Mock(side_effect=command)
        management = SimpleNamespace(call_command=self.commands)
        isolated = {
            'django': SimpleNamespace(setup=Mock()),
            'django.core': SimpleNamespace(management=management),
            'django.core.management.utils': SimpleNamespace(get_random_secret_key=Mock(return_value='test')),
        }
        with (
            patch.dict(sys.modules, isolated),
            patch.dict(os.environ, {}, clear=True),
            patch.object(sys, 'argv', ['main.py', *args]),
            patch.object(sys, 'path', sys.path.copy()),
            patch.object(os, 'chdir'),
        ):
            runpy.run_path(str(ROOT / 'main.py'), run_name='__main__')

    def test_cli_help(self):
        with patch('sys.stdout', new_callable=io.StringIO) as output, self.assertRaises(SystemExit) as result:
            self.run_cli('--help')
        self.assertEqual(result.exception.code, 0)
        self.assertIn('Kline service management', output.getvalue())
        self.commands.assert_not_called()

    def test_default_start_order(self):
        self.run_cli('start')
        self.assertEqual(self.commands.call_args_list, [
            call('collectstatic', '--no-input', '-c', verbosity=0, interactive=False),
            call('migrate'),
            call('start', 'all'),
        ])

    def test_failed_static_collection_stops_before_migration(self):
        with self.assertRaisesRegex(RuntimeError, 'collectstatic'):
            self.run_cli('start', fail_at='collectstatic')
        self.assertEqual(self.commands.call_count, 1)

    def test_failed_migration_never_starts_services(self):
        with self.assertLogs(level='ERROR'), self.assertRaises(SystemExit) as failure:
            self.run_cli('start', fail_at='migrate')
        self.assertEqual(failure.exception.code, 11)
        self.assertEqual(self.commands.call_count, 2)

    def test_service_start_reports_error(self):
        with self.assertLogs(level='ERROR'), self.assertRaisesRegex(RuntimeError, 'start'):
            self.run_cli('start', 'web', '-w', '2', fail_at='start')
        self.commands.assert_called_with('start', 'web', '--worker', '2')


class ProcessSupervisorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Only load the supervisor itself, with no real paths, PIDs or dependency configuration.
        hands = ModuleType('fake_deploy.hands')
        hands.CONFIG = {}
        hands.DEBUG = False
        hands.LOG_DIR = hands.TMP_DIR = 'mock'
        hands.__version__ = 'test'
        with patch.dict(sys.modules, {
            'fake_deploy.hands': hands,
            'daemon': SimpleNamespace(pidfile=Mock()),
        }):
            base = load_module('fake_deploy.services.base', SERVICES / 'services/base.py')
            sys.modules['fake_deploy.services.base'] = base
            cls.util = load_module('fake_deploy.utils', SERVICES / 'utils.py')
            cls.base = base
            cls.fake_os = base.os = cls.util.os = Mock()

        class StubService(base.BaseService):
            pid = 1234
            is_running = False

        cls.service_class = StubService

    def test_missing_pid_does_not_attach_to_a_process(self):
        self.service._process = None
        self.service.pid = 0
        with patch.object(self.base.psutil, 'Process') as lookup:
            self.assertIsNone(self.service.process)
            lookup.assert_not_called()

    def test_normal_poll_timeout_and_unexpected_failure(self):
        self.service._process.wait.side_effect = subprocess.TimeoutExpired('mock', 1)
        self.service_class._check(self.service)
        self.service._process.wait.side_effect = PermissionError('mock')
        with self.assertRaises(PermissionError):
            self.service_class._check(self.service)

    def setUp(self):
        self.fake_os.reset_mock()
        self.service = self.service_class(name='mock')
        self.service._check = Mock()
        self.service._rotate_log = Mock()
        self.service.start = Mock()
        self.service.remove_pid = Mock()
        self.service._process = Mock()

    def test_service_banner(self):
        util = self.util.ServicesUtil([])
        with patch.object(util, 'start'), patch.object(util, 'watch'), self.assertLogs(level='INFO') as logs:
            util.start_and_watch()
        self.assertEqual(logs.records[-1].getMessage(), 'Kline version test')

    def test_exhausted_retry_budget_and_exit_status(self):
        for _ in range(3):
            self.service.watch()
            self.assertFalse(self.service.EXIT_EVENT.is_set())
        util = self.util.ServicesUtil([self.service])
        util.stop = Mock()
        with patch.object(signal, 'signal'), self.assertLogs(level='ERROR'), self.assertRaises(RuntimeError):
            util.watch()
        self.assertEqual(self.service.start.call_count, 3)
        self.assertTrue(self.service.EXIT_EVENT.is_set())
        util.stop.assert_called_once_with()

    def test_recovery_resets_retry_budget(self):
        self.service.watch()
        self.assertEqual(self.service.retry, 1)
        self.service.is_running = True
        self.service.watch()
        self.assertEqual(self.service.retry, 0)

    def test_stop_waits_and_removes_pid_after_exit(self):
        self.service.is_running = True
        self.service._process.wait.side_effect = lambda **_: setattr(self.service, 'is_running', False)
        with patch('builtins.print'):
            self.service.stop()
        self.fake_os.kill.assert_called_once_with(self.service.pid, 15)
        self.service._process.wait.assert_called_once_with(timeout=self.service.STOP_TIMEOUT)
        self.service.remove_pid.assert_called_once_with()

    def test_timeout_preserves_pid(self):
        self.service.is_running = True
        self.service._process.wait.side_effect = subprocess.TimeoutExpired('mock', 10)
        with patch('builtins.print'), self.assertLogs(level='ERROR'):
            self.service.stop()
        self.service.remove_pid.assert_not_called()

    def test_partial_start_rolls_back_new_services_only(self):
        existing, started, broken = Mock(is_running=True), Mock(is_running=False), Mock(is_running=False)
        broken.start.side_effect = RuntimeError('startup')
        util = self.util.ServicesUtil([existing, started, broken])
        with self.assertRaisesRegex(RuntimeError, 'startup'):
            util.start()
        existing.stop.assert_not_called()
        started.stop.assert_called_once_with()
        broken.stop.assert_called_once_with()

    def test_normal_shutdown_restores_signal_handler(self):
        util = self.util.ServicesUtil([self.service])
        util.stop = Mock()
        with patch.object(signal, 'signal', return_value=signal.SIG_DFL) as install:
            def request_stop():
                install.call_args.args[1](signal.SIGTERM, None)
                return False

            util._watch = request_stop
            util.watch()
        install.assert_called_with(signal.SIGTERM, signal.SIG_DFL)
        util.stop.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
