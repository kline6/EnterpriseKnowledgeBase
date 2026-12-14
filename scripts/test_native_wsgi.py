"""Offline regressions for the native Uvicorn/Django WSGI boundary."""
import io
import runpy
import sys
import unittest
from http.cookies import SimpleCookie
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import h11

ENTRY = Path(__file__).resolve().parents[1] / 'apps' / 'kline' / 'wsgi' / 'native.py'


class NativeWsgiTests(unittest.TestCase):
    def response(self, headers):
        body = io.BytesIO(b'first\nsecond\n')
        start = Mock()

        def fixture(environ, start_response):
            start_response('200 OK', headers)
            return body

        # Load the actual adapter without running the production DB startup hooks.
        with patch.dict(sys.modules, {'kline.wsgi': SimpleNamespace(application=fixture)}):
            application = runpy.run_path(str(ENTRY))['application']
        return application({}, start), start, body

    def test_django_cookies_remain_separate_and_h11_accepts_them(self):
        jar = SimpleCookie()
        for key in ('first', 'second'):
            jar[key] = 'example'
            jar[key]['path'] = '/admin'
            jar[key]['httponly'] = True
        raw = [('Set-Cookie', cookie.output(header='')) for cookie in jar.values()]
        response, start, stream = self.response([('Content-Type', 'text/plain'), *raw])
        self.assertEqual(b''.join(response), b'first\nsecond\n')
        self.assertTrue(stream.closed)
        status, headers, exc_info = start.call_args.args
        self.assertEqual(status, '200 OK')
        self.assertIsNone(exc_info)
        self.assertEqual(headers, [('Content-Type', 'text/plain'), *[(k, v.strip()) for k, v in raw]])
        h11.Response(status_code=200, headers=headers)

    def test_early_disconnect_closes_an_unfinished_stream(self):
        response, _, stream = self.response([])
        self.assertEqual(next(response), b'first\n')
        self.assertFalse(stream.closed)
        response.close()
        self.assertTrue(stream.closed)


if __name__ == '__main__':
    unittest.main()
