"""Offline audio tests. Use --require-silk for real native round trips with synthesized tones."""

import importlib.util
import io
import math
import struct
import subprocess
import sys
import tempfile
import tomllib
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
NODE = ROOT / 'apps/application/flow/step_node/speech_to_text_step_node'
REQUIRE_SILK = '--require-silk' in sys.argv
if REQUIRE_SILK:
    sys.argv.remove('--require-silk')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def isolated_modules():
    def identity(message):
        return message

    modules = {
        'kline.settings': SimpleNamespace(TIME_ZONE='UTC'),
        'django.utils.translation': SimpleNamespace(gettext=identity, gettext_lazy=identity),
        'django.contrib.auth.hashers': SimpleNamespace(check_password=Mock(), make_password=Mock()),
        'django.core.files.uploadedfile': SimpleNamespace(InMemoryUploadedFile=Mock()),
        'pytz': Mock(),
        'openpyxl.cell.cell': SimpleNamespace(ILLEGAL_CHARACTERS_RE=Mock()),
        'pydub': SimpleNamespace(AudioSegment=Mock()),
        'rest_framework': SimpleNamespace(status=SimpleNamespace(
            HTTP_200_OK=200, HTTP_404_NOT_FOUND=404, HTTP_401_UNAUTHORIZED=401, HTTP_403_FORBIDDEN=403,
        )),
        'django.db.models': SimpleNamespace(QuerySet=Mock()),
        'application.flow.i_step_node': SimpleNamespace(NodeResult=lambda result, context: result),
        'application.flow.step_node.speech_to_text_step_node.i_speech_to_text_node':
            SimpleNamespace(ISpeechToTextNode=object),
        'knowledge.models': SimpleNamespace(File=object),
        'models_provider.tools': SimpleNamespace(get_model_instance_by_model_workspace_id=Mock()),
    }
    with patch.dict(sys.modules, modules):
        sys.modules['common.edition'] = load('common.edition', ROOT / 'apps/common/edition.py')
        error = load('common.exception.app_exception', ROOT / 'apps/common/exception/app_exception.py')
        sys.modules['common.exception.app_exception'] = error
        sys.modules['common.utils.silk_codec'] = load('common.utils.silk_codec', ROOT / 'apps/common/utils/silk_codec.py')
        common = load('common.utils.common', ROOT / 'apps/common/utils/common.py')
        sys.modules['common.utils.common'] = common
        speech = load('isolated_speech', NODE / 'impl/base_speech_to_text_node.py')
        yield common, speech


class AudioTests(unittest.TestCase):
    def setUp(self):
        modules = isolated_modules()
        self.common, self.speech = next(modules)
        self.addCleanup(modules.close)

    def test_reviewed_codec_declared(self):
        deps = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']['dependencies']
        self.assertFalse(any(dep.lower().startswith('pysilk') for dep in deps))
        lock = (ROOT / 'installer/requirements-silk.txt').read_text(encoding='utf-8')
        for dep in ('pilk-nogil==0.4.3', 'typing-extensions==4.16.0'):
            self.assertIn(dep, deps)
            self.assertIn(dep, lock)
        self.assertEqual(lock.count('--hash=sha256:'), 4)

    def test_invalid_silk_rejected_without_touching_input_or_target(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder, 'existing.mp3')
            target.write_bytes(b'preserve')
            for ext in ['sil', 'SiLk', 'SLK']:
                source = Path(folder, 'input.' + ext)
                source.write_bytes(b'input')
                for fn in [self.common.any_to_mp3, self.common.any_to_amr, self.common.sil_to_wav]:
                    with self.subTest(ext=ext, fn=fn.__name__), self.assertRaises(self.common.AppApiException) as ctx:
                        fn(source, target)
                    self.assertEqual(ctx.exception.code, 415)
                    self.assertIn('SILK', ctx.exception.message)
                    self.assertEqual(source.read_bytes(), b'input')
                    self.assertEqual(target.read_bytes(), b'preserve')
            self.common.AudioSegment.from_file.assert_not_called()

    def test_empty_truncated_or_too_large_input_never_reaches_native_code(self):
        codec = sys.modules['common.utils.silk_codec']
        with tempfile.TemporaryDirectory() as folder, patch.object(codec.subprocess, 'run') as run:
            source = Path(folder, 'voice.silk')
            for data in (b'', b'#!SILK_V3', b'\x02#!SILK_V3\x0a\0abc', b'#!SILK_V3\xff\xff',
                         b'#!SILK_V3' + bytes(codec.MAX_INPUT_BYTES)):
                source.write_bytes(data)
                with self.assertRaises(self.common.AppApiException):
                    self.common.sil_to_wav(source, Path(folder, 'output.wav'))
            run.assert_not_called()

    def test_worker_is_bounded_and_unavailable_is_not_a_success(self):
        codec = sys.modules['common.utils.silk_codec']
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, 'voice.amr')
            source.write_bytes(b'\x02#!SILK_V3' + b'\x04\x00abcd' * 2)
            target = Path(folder, 'out.mp3')
            target.write_bytes(b'keep')
            for problem in (FileNotFoundError(), subprocess.TimeoutExpired('silk', 10)):
                with patch.object(codec.subprocess, 'run', side_effect=problem) as run:
                    with self.assertRaises(self.common.AppApiException) as ctx:
                        self.common.any_to_mp3(source, target)
                    self.assertEqual(ctx.exception.code, 503)
                    self.assertLessEqual(run.call_args.kwargs['timeout'], 15)
                    self.assertNotIn(str(source), run.call_args.args[0])
                    self.assertEqual(target.read_bytes(), b'keep')
            self.common.AudioSegment.from_file.assert_not_called()

    def test_silk_never_overwrites_its_source(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, 'input.silk')
            source.write_bytes(b'original')
            for fn in [self.common.any_to_mp3, self.common.any_to_amr, self.common.sil_to_wav]:
                with self.assertRaises(self.common.AppApiException):
                    fn(source, source)
                self.assertEqual(source.read_bytes(), b'original')

    def test_ordinary_formats_keep_copy_and_conversion_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            for ext, rate, fn in [('mp3', 16000, self.common.any_to_mp3), ('amr', 8000, self.common.any_to_amr)]:
                source = Path(folder, 'input.' + ext.upper())
                target = Path(folder, 'copy.' + ext)
                source.write_bytes(b'copy')
                fn(source, target)
                self.assertEqual(target.read_bytes(), b'copy')
                audio = Mock(duration_seconds=1.5)
                self.common.AudioSegment.from_file.return_value.set_frame_rate.return_value = audio
                wav = Path(folder, 'input.wav')
                wav.write_bytes(b'RIFF')
                fn(wav, target)
                self.common.AudioSegment.from_file.return_value.set_frame_rate.assert_called_with(rate)
                audio.export.assert_called_once_with(target, format=ext)

    def exercise_node(self, name, *, source=b'input bytes', conversion_error=None, model_error=None):
        directories = []

        def tempdir(**kwargs):
            directory = tempfile.TemporaryDirectory(**kwargs)
            directories.append(Path(directory.name))
            return directory

        self.speech.tempfile = SimpleNamespace(TemporaryDirectory=tempdir)
        self.speech.QuerySet.return_value.filter.return_value.first.return_value = SimpleNamespace(
            file_name=name, get_bytes=lambda: source,
        )
        self.speech.split_and_transcribe = Mock(return_value='text', side_effect=model_error)
        if conversion_error:
            self.speech.any_to_mp3 = Mock(side_effect=conversion_error)
        node = self.speech.BaseSpeechToTextNode()
        node.workflow_manage = SimpleNamespace(get_body=lambda: {'workspace_id': 'test'})
        node.context = {}
        try:
            return node.execute('test-model', [{'file_id': 'test'}])
        finally:
            self.assertEqual(len(directories), 1)
            self.assertFalse(directories[0].exists())

    def test_cleanup_on_success(self):
        self.assertEqual(self.exercise_node('sample.mp3')['result'], 'text')

    def test_cleanup_on_invalid_silk(self):
        with self.assertRaises(self.common.AppApiException) as ctx:
            self.exercise_node('sample.SILK')
        self.assertEqual(ctx.exception.code, 415)
        self.speech.split_and_transcribe.assert_not_called()

    @unittest.skipUnless(REQUIRE_SILK, 'Use --require-silk in a verified codec environment')
    def test_real_standard_and_wechat_silk_round_trip(self):
        import pilk_nogil

        tone = b''.join(struct.pack('<h', int(13000 * math.sin(2 * math.pi * 440 * n / 24000)))
                        for n in range(24000))
        with tempfile.TemporaryDirectory() as folder:
            for tencent, suffix in [(False, 'sil'), (True, 'SiLk'), (True, 'SLK'), (True, 'amr')]:
                encoded = pilk_nogil.encode(tone, None, pcm_rate=24000, tencent=tencent)
                self.assertTrue(encoded.startswith((b'\x02' if tencent else b'') + b'#!SILK_V3'))
                source = Path(folder, '语音.' + suffix)
                source.write_bytes(encoded)
                destination = Path(folder, 'sample.wav')
                self.common.sil_to_wav(source, destination)
                with wave.open(str(destination), 'rb') as wav:
                    self.assertEqual(wav.getparams()[:4], (1, 2, 24000, 24000))
                    decoded = wav.readframes(24000)
                    self.assertTrue(any(decoded))
                    self.assertEqual(decoded, pilk_nogil.decode(encoded, None, pcm_rate=24000))
                self.assertEqual(source.read_bytes(), encoded)
            # Use the real decoder, mock only the media exporter and external STT.
            audio = self.common.AudioSegment.return_value
            audio.duration_seconds = 1.0

            def export(buffer, **kwargs):
                self.assertIsInstance(buffer, io.BytesIO)
                buffer.write(b'exported-' + kwargs['format'].encode())

            audio.export.side_effect = export
            self.assertEqual(self.common.any_to_amr(source, destination), 1000)
            self.assertEqual(destination.read_bytes(), b'exported-amr')
            self.assertEqual(self.common.AudioSegment.call_args.kwargs['frame_rate'], 8000)
            self.assertEqual(self.exercise_node('voice.SLK', source=encoded)['result'], 'text')
            self.assertEqual(self.common.AudioSegment.call_args.kwargs['frame_rate'], 16000)
            self.speech.split_and_transcribe.assert_called_once()
            self.common.AudioSegment.from_file.assert_not_called()
            with self.assertRaises(self.common.AppApiException):
                self.exercise_node('voice.silk', source=encoded[:-1])
            self.speech.split_and_transcribe.assert_not_called()

    def test_cleanup_on_decode_failure(self):
        with self.assertRaisesRegex(ValueError, 'bad format'):
            self.exercise_node('sample.wav', conversion_error=ValueError('bad format'))

    def test_cleanup_on_model_failure(self):
        with self.assertRaisesRegex(ValueError, 'transcription failed'):
            self.exercise_node('sample.mp3', model_error=ValueError('transcription failed'))


if __name__ == '__main__':
    unittest.main()
