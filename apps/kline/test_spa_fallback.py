"""History routes and static files must remain distinct under both UI prefixes."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch

from django.test import SimpleTestCase

from kline.urls import web


class SpaRoutingTests(SimpleTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for app in ('admin', 'chat'):
            folder = self.root / app
            (folder / 'assets').mkdir(parents=True)
            (folder / 'assets' / 'entry.js').write_text('export default 1', encoding='utf-8')
            (folder / 'favicon.ico').write_bytes(b'icon')
            (folder / 'index.html').write_text(
                f"""<script>window.Kline = {{prefix: '/{app}', chatPrefix: '/chat'}}</script>
                <script type="module" src="/{app}/assets/entry.js"></script><link href="./favicon.ico">""",
                encoding='utf-8',
            )
        self.enterContext(patch.object(web.settings, 'STATIC_ROOT', str(self.root)))
        self.mount('/admin', '/chat')

    def mount(self, admin, chat):
        self.enterContext(patch.object(web, 'admin_ui_prefix', admin))
        self.enterContext(patch.object(web, 'chat_ui_prefix', chat))
        urls = ModuleType('spa_test_urlconf')
        urls.urlpatterns = web._ui_patterns()
        urls.handler404 = web.page_not_found
        self.enterContext(self.settings(ROOT_URLCONF=urls, DEBUG=False))

    def test_root_and_history_routes(self):
        self.assertRedirects(self.client.get('/'), '/admin/', fetch_redirect_response=False)
        for url in ('/admin', '/admin/', '/admin/index.html', '/admin/system/role',
                    '/admin/reset_password/code/test@example.com'):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), 'src="/admin/assets/entry.js"')
        self.assertContains(self.client.get('/chat/share/link'), 'src="/chat/assets/entry.js"')

    def test_missing_indexes_never_raise_or_redirect_to_themselves(self):
        for app in ('admin', 'chat'):
            (self.root / app / 'index.html').unlink()
            for relative in ('/', '/index.html', '/nested/page'):
                with self.subTest(app=app, relative=relative):
                    self.assertEqual(self.client.get('/' + app + relative).status_code, 404)

    def test_missing_api_including_bare_prefix_remains_json(self):
        for app in ('admin', 'chat'):
            for suffix in ('/api', '/api/', '/api/not-found', '/api/data.js'):
                with self.subTest(app=app, suffix=suffix):
                    response = self.client.get('/' + app + suffix)
                    self.assertEqual(response.status_code, 404)
                    self.assertEqual(response.json()['code'], 404)
        self.assertEqual(self.client.post('/admin/api/unknown').json()['code'], 404)

    def test_unrelated_paths_assets_and_post_are_not_spa_pages(self):
        for url in ('/administrator', '/chatty', '/admin/assets/missing.js', '/chat/assets/missing',
                    '/admin/api-doc/unknown.css', '/admin/oss/missing', '/chat/missing.svg', '/admin/lost.js.map'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post('/admin/system/role').status_code, 404)

    def test_real_assets_and_legacy_nested_urls(self):
        response = self.client.get('/admin/assets/entry.js')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'export default 1')
        self.assertRedirects(self.client.get('/admin/system/assets/entry.js?v=2'),
                             '/admin/assets/entry.js?v=2', fetch_redirect_response=False)
        self.assertRedirects(self.client.get('/chat/link/favicon.ico'), '/chat/favicon.ico',
                             fetch_redirect_response=False)

    def test_custom_and_nested_prefixes(self):
        self.mount('/console.v2', '/console.v2/dialog')
        self.assertEqual(self.client.get('/consoleXv2/system').status_code, 404)
        page = self.client.get('/console.v2/index.html')
        self.assertContains(page, "prefix: '/console.v2'")
        self.assertContains(page, "chatPrefix: '/console.v2/dialog'")
        self.assertContains(page, 'src="/console.v2/assets/entry.js"')
        self.assertContains(page, 'href="/console.v2/favicon.ico"')
        self.assertContains(self.client.get('/console.v2/dialog/link'), 'src="/console.v2/dialog/assets/entry.js"')
        self.assertRedirects(self.client.get('/chat/assets/entry.js'), '/console.v2/dialog/assets/entry.js',
                             fetch_redirect_response=False)
        self.assertEqual(self.client.get('/console.v2/dialog/api/test').status_code, 404)

    def test_script_name_is_included_once(self):
        response = self.client.get('/admin/system/role', SCRIPT_NAME='/proxy')
        self.assertContains(response, "prefix: '/proxy/admin'")
        self.assertContains(response, 'src="/proxy/admin/assets/entry.js"')
        self.assertContains(response, "chatPrefix: '/proxy/chat'")
