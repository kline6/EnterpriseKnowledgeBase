"""Run .venv/Scripts/python.exe -B scripts/verify_admin_postgres.py on Windows.

Creates and removes a dedicated local PostgreSQL 16+ cluster under this checkout's tmp/.
No existing PostgreSQL, Docker, Redis or project configuration is used. This exercises the
admin schema, not the optional pgvector-dependent knowledge/resource migrations.
"""
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path
from threading import Barrier
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import django
import psycopg
from django.conf import settings
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
PG_BIN = Path('C:/Program Files/PostgreSQL/16/bin')
HOST = '127.0.0.1'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


@contextmanager
def temporary_cluster():
    for exe in ('postgres.exe', 'pg_ctl.exe', 'initdb.exe'):
        require((PG_BIN / exe).is_file(), f'Missing PostgreSQL executable: {exe}')
    parent = ROOT / 'tmp'
    parent.mkdir(exist_ok=True)
    require(parent.resolve() == parent, 'Refusing a redirected scratch directory')
    work = Path(tempfile.mkdtemp(prefix='pg-admin-test-', dir=parent)).resolve()
    require(work.parent == parent and work.name.startswith('pg-admin-test-'), 'Invalid test directory')
    data = work / 'cluster'
    pid = data / 'postmaster.pid'
    pwfile = work / 'bootstrap-password'
    user = 'admin_test_' + secrets.token_hex(8)
    password = secrets.token_urlsafe(32)
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith('PG')}
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    ctl = [str(PG_BIN / 'pg_ctl.exe'), '-D', str(data), '-w', '-t', '30']

    def run(args):
        # PostgreSQL inherits subprocess handles on Windows. Do not use a pipe
        # here: a started postmaster would keep that pipe open until shutdown.
        logfile = work / 'control.log'
        with logfile.open('ab') as output:
            proc = subprocess.run(args, env=env, cwd=work, creationflags=flags, timeout=55,
                                  stdout=output, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        if proc.returncode:
            error = logfile.read_text(encoding='utf-8', errors='replace')
            raise RuntimeError(f'{Path(args[0]).name} failed: {error[-1800:]}')

    try:
        pwfile.write_text(password + '\n', encoding='ascii')
        try:
            run([str(PG_BIN / 'initdb.exe'), '-D', str(data), '-E', 'UTF8', '--locale=C',
                 '--auth=scram-sha-256', '-U', user, f'--pwfile={pwfile}'])
        finally:
            pwfile.unlink(missing_ok=True)
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            port = sock.getsockname()[1]
        options = (f'-h {HOST} -p {port} -c shared_buffers=16MB -c max_connections=20 '
                   '-c work_mem=2MB -c jit=off -c max_parallel_workers=0 -c statement_timeout=15000')
        run([*ctl, '-l', str(work / 'server.log'), '-o', options, 'start'])
        details = pid.read_text(encoding='utf-8').splitlines()
        require(Path(details[1]).resolve() == data and int(details[3]) == port, 'Unexpected server identity')
        connect = dict(host=HOST, hostaddr=HOST, port=port, user=user, password=password,
                       connect_timeout=5, sslmode='disable')
        with psycopg.connect(dbname='postgres', autocommit=True, **connect) as conn:
            db_dir, bind, version = conn.execute(
                "SELECT current_setting('data_directory'), current_setting('listen_addresses'), version()"
            ).fetchone()
            require(Path(db_dir).resolve() == data and bind == HOST, 'Unexpected PostgreSQL server')
            print(version.split(',')[0], 'isolated loopback cluster verified')
            db = 'fixture_' + secrets.token_hex(8)
            # Install on a clean database whose collation marker represents an earlier ICU version.
            conn.execute(sql.SQL(
                "CREATE DATABASE {} TEMPLATE template0 LOCALE_PROVIDER icu ICU_LOCALE 'en-US' "
                "COLLATION_VERSION '0.0-fixture'"
            ).format(sql.Identifier(db)))
        yield {'ENGINE': 'django.db.backends.postgresql', 'NAME': db, 'USER': user, 'PASSWORD': password,
               'HOST': HOST, 'PORT': port, 'OPTIONS': {'hostaddr': HOST, 'sslmode': 'disable', 'connect_timeout': 5}}, data
    finally:
        if pid.is_file():
            identity = pid.read_text(encoding='utf-8').splitlines()
            require(Path(identity[1]).resolve() == data and int(identity[3]) == port, 'Not our server; refusing stop')
            run([*ctl, '-m', 'fast', 'stop'])
        require(not pid.exists() and work.resolve() == work and work.parent == parent
                and work.name.startswith('pg-admin-test-'), 'Refusing to remove an active or unrelated directory')
        shutil.rmtree(work)
        print('Temporary PostgreSQL fixture removed.')


def configure(database, data):
    sys.path.insert(0, str(ROOT / 'apps'))
    settings.configure(
        SECRET_KEY=secrets.token_urlsafe(32),
        INSTALLED_APPS=['django.contrib.contenttypes', 'users.apps.UsersConfig', 'system_manage',
                        'models_provider', 'knowledge'],
        DATABASES={'default': database},
        USE_TZ=True, TIME_ZONE='Asia/Shanghai', USE_I18N=False,
        CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
        AUTH_HANDLES=[], CHAT_AUTH_HANDLES=[],
        REST_FRAMEWORK={'UNAUTHENTICATED_USER': None, 'DEFAULT_AUTHENTICATION_CLASSES': []},
    )
    for name in ('kline.settings', 'kline.const', 'system_manage.views', 'system_manage.serializers'):
        package = ModuleType(name)
        package.__path__ = [str(ROOT.joinpath('apps', *name.split('.')))]
        sys.modules[name] = package
    sys.modules['kline.settings'].edition = 'CE'
    sys.modules['kline.settings'].TIME_ZONE = settings.TIME_ZONE
    sys.modules['kline.const'].CONFIG = {'DEFAULT_PASSWORD': secrets.token_urlsafe(32)}
    with patch('users.apps.UsersConfig.ready'):
        django.setup()
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_setting('data_directory'), inet_server_port()")
        db, db_dir, port = cursor.fetchone()
    require(db == database['NAME'] and Path(db_dir).resolve() == data and port == database['PORT'],
            'Django did not select the isolated cluster')


def collation_matches():
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute('''SELECT datcollversion IS NOT DISTINCT FROM pg_database_collation_actual_version(oid)
                          FROM pg_database WHERE datname = current_database()''')
        return cursor.fetchone()[0]


def apply_stage(state, app, number):
    from django.db import connection, migrations

    path, = (ROOT / 'apps' / app / 'migrations').glob(f'{number:04d}_*.py')
    migration = import_module(f'{app}.migrations.{path.stem}').Migration(path.stem, app)
    if app == 'system_manage' and number in (3, 5):
        # Not a full-stack migration: the data callbacks require pre-existing RAG, model
        # and tool tables. Apply only the admin schema changes in these two stages.
        migration.operations = [op for op in migration.operations if not isinstance(op, migrations.RunPython)]
    with connection.schema_editor(atomic=migration.atomic) as editor:
        return migration.apply(state, editor)


def build_admin_schema():
    from django.db.migrations.state import ProjectState

    require(not collation_matches(), 'Fixture does not simulate an ICU version change')
    state = apply_stage(ProjectState(), 'users', 1)
    for number in range(1, 10):
        state = apply_stage(state, 'system_manage', number)
        if number in (2, 6):
            require(collation_matches(), 'Collation repair did not finish')
    print('PASS: clean users and admin schema through 0009; 0002 repaired ICU mismatch; 0006 healthy recheck.')
    print('Scope: 0003 and 0005 cross-application data callbacks excluded; no pgvector schema.')
    return state


def rollback_stage(state_before, number):
    from django.db import connection

    path, = (ROOT / 'apps' / 'system_manage' / 'migrations').glob(f'{number:04d}_*.py')
    migration = import_module(f'system_manage.migrations.{path.stem}').Migration(path.stem, 'system_manage')
    with connection.schema_editor(atomic=migration.atomic) as editor:
        migration.unapply(state_before.clone(), editor)


def constraints():
    from django.db import connection

    with connection.cursor() as cursor:
        return connection.introspection.get_constraints(cursor, 'workspace_user_relation')


def log_plan():
    from django.db import connection
    from system_manage.models.operate_log import OperateLog

    with connection.cursor() as cursor:
        cursor.execute('ANALYZE operate_log')
    page = OperateLog.objects.order_by('-operate_time', '-id')[:20]
    plan = json.loads(page.explain(format='json', analyze=True, buffers=True))[0]['Plan']
    print('Log page plan:', plan['Node Type'], '->', plan['Plans'][0]['Node Type'],
          'index =', plan['Plans'][0].get('Index Name', '-'),
          'shared hit blocks =', plan['Shared Hit Blocks'])
    return plan


def check_upgrade(state):
    from uuid import uuid4
    from django.db import IntegrityError, connection, transaction
    from system_manage.models.workspace import Workspace, WorkspaceUserRelation as Member
    from system_manage.models.operate_log import OperateLog
    from users.models import User

    user = User.objects.create(username='legacy', nick_name='Fixture', role='USER')
    space = Workspace.objects.create(name='Legacy')
    rel = Member.objects.create(workspace=space, user=user, role='USER')
    second_role = Member.objects.create(workspace=space, user=user, role='WORKSPACE_MANAGE')
    # Only in this private 0009 fixture: insert historical invalid rows inside savepoints.
    cases = [
        ('duplicate', {'workspace': space, 'user': user}),
        ('orphan workspace_id', {'workspace_id': uuid4(), 'user': user}),
        ('orphan user_id', {'workspace': space, 'user_id': uuid4()}),
    ]
    for problem, values in cases:
        with transaction.atomic():
            row = Member.objects.create(**values)
            before = list(Member.objects.order_by('pk').values())
            try:
                apply_stage(state.clone(), 'system_manage', 10)
            except RuntimeError as exc:
                require(problem in str(exc), 'Incorrect legacy preflight message')
            else:
                raise AssertionError(f'Preflight missed {problem}')
            require(list(Member.objects.order_by('pk').values()) == before,
                    'Preflight changed historical data')
            require('workspace_member_role_uniq' not in constraints(), 'Partial constraint applied')
            require(Member.objects.filter(pk=row.pk).exists(), 'Preflight removed the fixture row')
            transaction.set_rollback(True)
    print('PASS: duplicate, missing workspace and missing user all stopped without changing rows.')

    with connection.cursor() as cursor:
        cursor.execute("""
            INSERT INTO operate_log
                (id, menu, menu_label, operate, operation_object, user_id, user_name,
                 workspace_id, workspace_name, status, ip_address, details, operate_time)
            SELECT gen_random_uuid(), 'user', 'Users', 'Create', '{}'::jsonb, '', 'Fixture',
                   'default', 'default', '200', '127.0.0.1', '{}'::jsonb,
                   now() - (n / 5) * interval '1 second'
            FROM generate_series(1, 20000) AS series(n)
        """)
    before_plan = log_plan()
    before_page = list(OperateLog.objects.order_by('-operate_time', '-id').values_list('pk', flat=True)[:20])
    state10 = apply_stage(state.clone(), 'system_manage', 10)
    constraints_after = constraints()
    require(constraints_after['workspace_member_role_uniq']['unique'], 'Missing unique member constraint')
    require(sum(bool(c['foreign_key']) for c in constraints_after.values()) == 2, 'Missing member foreign keys')
    require(set(Member.objects.values_list('pk', flat=True)) == {rel.pk, second_role.pk},
            'Distinct valid roles did not survive the upgrade')
    for problem, values in cases:
        try:
            with transaction.atomic():
                Member.objects.create(**values)
        except IntegrityError:
            continue
        raise AssertionError(f'Database accepted {problem}')
    print('PASS: distinct roles preserved; database rejects duplicate or orphan membership inserts.')
    state11 = apply_stage(state10.clone(), 'system_manage', 11)
    from django.apps import apps
    from django.db.migrations.state import ProjectState
    live = ProjectState.from_apps(apps)
    for model in ('workspaceuserrelation', 'operatelog'):
        original = state11.models['system_manage', model]
        current = live.models['system_manage', model]
        for option in ('constraints', 'indexes'):
            require(original.options.get(option, []) == current.options.get(option, []),
                    f'{model} migration {option} do not match the model')
        for field in ('workspace', 'user') if model == 'workspaceuserrelation' else ():
            require(original.fields[field].db_constraint and current.fields[field].db_constraint,
                    'Foreign key constraint state does not match the model')
    after_plan = log_plan()
    require(before_plan['Plans'][0]['Node Type'] == 'Sort', 'Fixture did not reproduce the original sort')
    require(after_plan['Plans'][0].get('Index Name') == 'operate_log_time_id_idx', 'New paging index not used')
    require(before_page == list(OperateLog.objects.order_by('-operate_time', '-id').values_list('pk', flat=True)[:20]),
            'Log page changed after index addition')

    rollback_stage(state10, 11)
    rollback_stage(state, 10)
    old = constraints()
    require('workspace_member_role_uniq' not in old and not any(c['foreign_key'] for c in old.values()),
            'Rollback left membership constraints behind')
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('operate_log_time_id_idx')")
        require(cursor.fetchone()[0] is None, 'Rollback left the log index behind')
    require(OperateLog.objects.count() == 20000 and Member.objects.count() == 2, 'Rollback changed fixture data')
    state10 = apply_stage(state.clone(), 'system_manage', 10)
    apply_stage(state10, 'system_manage', 11)
    print('PASS: 0010/0011 reverse then reapply with 20,000 logs and two roles preserved.')


def check_concurrency():
    from django.db import connections
    from django.urls import resolve
    from rest_framework.test import APIRequestFactory, force_authenticate
    from system_manage.models.workspace import Workspace, WorkspaceUserRelation as Member
    from users.models import User
    from verify_admin_database import admin_routes

    routes = admin_routes()
    actor = User.objects.get(username='admin')
    users = User.objects.bulk_create([
        User(username=f'parallel-{n}', nick_name=f'Parallel {n}', role='USER') for n in range(12)
    ])
    space = Workspace.objects.create(name='Parallel')
    group = [{'user_ids': [str(user.pk) for user in users], 'role_ids': ['USER', 'WORKSPACE_MANAGE']}]
    barrier = Barrier(6)

    def post(path, data):
        try:
            match = resolve(path, urlconf=routes)
            request = APIRequestFactory().post(path, data=data, format='json')
            force_authenticate(request, user=actor, token=SimpleNamespace(role_list=['ADMIN'], permission_list=[]))
            barrier.wait(timeout=10)
            response = match.func(request, **match.kwargs)
            return json.loads(response.content)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=6) as pool:
        added = list(pool.map(lambda _: post(f'/admin/api/workspace/{space.pk}/add_member', group), range(6)))
        require(all(row['code'] == 200 for row in added), 'Concurrent add returned an error')
        require(sorted(row['data'] for row in added) == [0, 0, 0, 0, 0, 24], 'Concurrent member count mismatch')
        require(Member.objects.filter(workspace=space).count() == 24, 'Duplicate or missed role assignments')
        created = list(pool.map(lambda _: post('/admin/api/workspace', {'name': 'Only once'}), range(6)))
        require(sum(row['code'] == 200 for row in created) == 1, 'Duplicate workspace creation was not rejected')
        require(Workspace.objects.filter(name='Only once').count() == 1, 'Unexpected number of created workspaces')
    print('PASS: six concurrent membership batches -> 24 distinct rows; six same-name creates -> one success.')


def main():
    # Ignore libpq service files and connection defaults inherited from the user's shell.
    for key in list(os.environ):
        if key.upper().startswith('PG'):
            del os.environ[key]
    with temporary_cluster() as (database, data):
        try:
            configure(database, data)
            state = build_admin_schema()
            check_upgrade(state)
            check_concurrency()
        finally:
            if settings.configured:
                from django.db import connections
                connections.close_all()


if __name__ == '__main__':
    main()
