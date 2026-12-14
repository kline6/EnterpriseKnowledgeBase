"""Run the isolated resource and SPA regressions without manage.py, migrations or app services.

From the checkout: .venv\\Scripts\\python.exe -B scripts\\test_resource_routes.py
Django uses four real ORM tables in SQLite :memory:. Unrelated URL providers and the
users startup hook are intentionally absent; this is not a full PostgreSQL or login test.
"""
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def module(name, **attributes):
    stub = ModuleType(name)
    vars(stub).update(attributes)
    sys.modules[name] = stub


def main():
    sys.path.insert(0, str(ROOT / 'apps'))
    import django
    from django.apps import AppConfig
    from django.conf import settings

    class NoHooksUsers(AppConfig):
        name = 'users'

    # Disable users.apps.UsersConfig.ready(), which normally starts Celery integrations.
    module('isolated_apps', NoHooksUsers=NoHooksUsers)
    settings.configure(
        DEBUG=False, ALLOWED_HOSTS=['testserver'], ROOT_URLCONF='kline.urls.web',
        STATIC_ROOT=str(ROOT / 'apps' / 'static'), SECRET_KEY='isolated-local-tests',
        DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
        AUTH_HANDLES=[], CHAT_AUTH_HANDLES=[], TIME_ZONE='UTC', USE_I18N=False,
        REST_FRAMEWORK={'UNAUTHENTICATED_USER': None, 'DEFAULT_AUTHENTICATION_CLASSES': []},
        INSTALLED_APPS=['isolated_apps.NoHooksUsers', 'system_manage', 'models_provider', 'django.contrib.contenttypes'],
    )
    from common.edition import EDITION
    from kline.conf import Config

    module('kline.settings', DEBUG=False, STATIC_ROOT=settings.STATIC_ROOT,
           TIME_ZONE=settings.TIME_ZONE, edition=EDITION)
    module('kline.const', CONFIG=Config())
    module('system_manage.views', __path__=[str(ROOT / 'apps' / 'system_manage' / 'views')])
    for name in ('users.urls', 'tools.urls', 'models_provider.urls', 'folders.urls', 'knowledge.urls',
                 'system_manage.urls', 'application.urls', 'trigger.urls', 'oss.urls', 'homepage.urls',
                 'chat.urls', 'oss.retrieval_urls'):
        module(name, app_name=name.split('.')[0], urlpatterns=[])
    django.setup()

    from django.db import connection
    from models_provider.models import Model
    from system_manage.models.resource_mapping import ResourceMapping
    from system_manage.models.workspace import Workspace
    from users.models import User

    if connection.vendor != 'sqlite' or connection.settings_dict['NAME'] != ':memory:':
        raise RuntimeError('Only an isolated in-memory SQLite database is permitted')
    with connection.schema_editor() as editor:
        for model in (User, Workspace, ResourceMapping, Model):
            editor.create_model(model)
    print(f'Django {django.get_version()} | SQLite :memory: | no migrations')
    suites = unittest.defaultTestLoader.loadTestsFromNames([
        'system_manage.test_resource_alias', 'kline.test_spa_fallback',
    ])
    return not unittest.TextTestRunner(verbosity=2).run(suites).wasSuccessful()


if __name__ == '__main__':
    if (ROOT / 'tmp').is_dir():
        tempfile.tempdir = str(ROOT / 'tmp')
    sys.exit(main())
