"""Full Windows PG 16.14 + pgvector integration, using no installed database.

    .venv/Scripts/python.exe -B scripts/verify_full_postgres.py --download-pgvector

Requires the project's Python environment including zstandard, PostgreSQL 16.14
binaries and the specified conda-forge release. Downloads only this pinned package,
verifies its SHA-256, and extracts only three files into a disposable PostgreSQL
copy (not Program Files). Scratch data, extensions and credentials are discarded.
No Celery, Redis, real config, existing database, or running service is needed.
"""
import argparse
import ast
import hashlib
import io
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from unittest.mock import patch
from uuid import uuid4

import django
import psycopg
import zstandard
from django.conf import settings
from psycopg import sql

import verify_admin_postgres as admin
from verify_admin_postgres import HOST, ROOT, collation_matches, require

PACKAGE = 'pgvector-0.8.3-h2466b09_0.conda'
SHA256 = '7884f3798dc4db27d9b978ceb7c653798ad7ff03b17c9b4d948a41e089b5b813'
SIZE = 149038
APP_DIR = ROOT / 'apps'
MODEL_ID = '42f63a3d-427e-11ef-b3ec-a8a1595801ab'
APPS = ('application', 'knowledge', 'models_provider', 'system_manage', 'tools', 'trigger', 'users')


def copy_extension(target, package):
    require(len(package) == SIZE and hashlib.sha256(package).hexdigest() == SHA256, 'pgvector checksum mismatch')
    files = {
        'Library/lib/vector.dll': target / 'lib/vector.dll',
        'Library/share/extension/vector.control': target / 'share/extension/vector.control',
        'Library/share/extension/vector--0.8.3.sql': target / 'share/extension/vector--0.8.3.sql',
    }
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        entry, = [n for n in archive.namelist() if n.startswith('pkg-') and n.endswith('.tar.zst')]
        with zstandard.ZstdDecompressor().stream_reader(archive.open(entry)) as stream:
            with tarfile.open(fileobj=stream, mode='r|') as tar:
                for item in tar:
                    if item.name in files:
                        require(item.isfile() and item.size < 500_000, 'Unexpected pgvector file')
                        files.pop(item.name).write_bytes(tar.extractfile(item).read())
    require(not files, 'Missing pgvector files')


@contextmanager
def vector_cluster(package):
    version = subprocess.check_output([admin.PG_BIN / 'postgres.exe', '--version'], text=True)
    require(version.strip().endswith(' 16.14'), 'Expected PostgreSQL 16.14 binaries for this pgvector build')
    parent = ROOT / 'tmp'
    parent.mkdir(exist_ok=True)
    require(parent.resolve() == parent, 'Unexpected scratch directory')
    with tempfile.TemporaryDirectory(prefix='pg-vector-bin-', dir=parent) as folder:
        target = Path(folder).resolve()
        require(target.parent == parent and target.name.startswith('pg-vector-bin-'), 'Unexpected binary directory')
        (target / 'bin').mkdir()
        for file in admin.PG_BIN.iterdir():
            if file.suffix.lower() == '.dll' or file.name in {'postgres.exe', 'pg_ctl.exe', 'initdb.exe'}:
                shutil.copyfile(file, target / 'bin' / file.name)
        for name in ('lib', 'share'):
            shutil.copytree(admin.PG_BIN.parent / name, target / name)
        copy_extension(target, package)
        with patch.object(admin, 'PG_BIN', target / 'bin'), admin.temporary_cluster() as (db, data):
            yield db, data


def configure(database, data):
    config = ast.parse((APP_DIR / 'kline/settings/base/web.py').read_text(encoding='utf-8'))
    installed, = [ast.literal_eval(node.value) for node in config.body if isinstance(node, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == 'INSTALLED_APPS' for t in node.targets)]
    sys.path.insert(0, str(APP_DIR))
    settings.configure(
        SECRET_KEY=secrets.token_urlsafe(32), INSTALLED_APPS=installed, DATABASES={'default': database},
        DEFAULT_AUTO_FIELD='django.db.models.BigAutoField', USE_TZ=True, TIME_ZONE='Asia/Shanghai', USE_I18N=False,
        CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
        AUTH_HANDLES=[], CHAT_AUTH_HANDLES=[],
        REST_FRAMEWORK={'UNAUTHENTICATED_USER': None, 'DEFAULT_AUTHENTICATION_CLASSES': []},
    )
    for name in ('kline.settings', 'kline.const'):
        sys.modules[name] = ModuleType(name)
    sys.modules['kline.settings'].edition = 'CE'
    sys.modules['kline.settings'].TIME_ZONE = settings.TIME_ZONE
    const = sys.modules['kline.const']
    const.PROJECT_DIR = str(ROOT)
    const.BASE_DIR = str(APP_DIR)
    const.LOG_DIR = str(data.parent)
    from kline.conf import Config
    const.CONFIG = Config({'DEFAULT_PASSWORD': secrets.token_urlsafe(32), 'EMBEDDING_MODEL_NAME': 'fixture',
                    'EMBEDDING_MODEL_PATH': str(data.parent / 'model')})
    with patch('users.apps.UsersConfig.ready'):
        django.setup()


def second_database(db, data):
    name = 'upgrade_' + secrets.token_hex(8)
    with psycopg.connect(host=HOST, hostaddr=HOST, port=db['PORT'], user=db['USER'], password=db['PASSWORD'],
                         dbname='postgres', autocommit=True, connect_timeout=5, sslmode='disable') as conn:
        location, port = conn.execute("SELECT current_setting('data_directory'), inet_server_port()").fetchone()
        require(Path(location).resolve() == data and port == db['PORT'], 'Unexpected PostgreSQL instance')
        conn.execute(sql.SQL('CREATE DATABASE {} TEMPLATE template0').format(sql.Identifier(name)))
    return name


def prepare_database(name, data, port):
    from django.core.cache import caches
    from django.db import connection, connections

    connections.close_all()
    caches['default'].clear()
    connection.settings_dict['NAME'] = name
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_setting('data_directory'), inet_server_port()")
        db, db_dir, db_port = cursor.fetchone()
        require(db == name and Path(db_dir).resolve() == data and port == db_port, 'Fixture identity mismatch')
        # Match installer/init.sql without creating or addressing a database called kline.
        cursor.execute('CREATE EXTENSION vector')
        cursor.execute("SELECT extversion, '[1,2,3]'::vector <-> '[1,2,5]'::vector "
                       "FROM pg_extension WHERE extname = 'vector'")
        require(cursor.fetchone() == ('0.8.3', 2.0), 'pgvector activation or distance mismatch')


def stage(*targets):
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connection)
    nodes = [executor.loader.get_migration_by_prefix(app, f'{number:04d}') for app, number in targets]
    return executor.migrate([(m.app_label, m.name) for m in nodes]).apps


def full_migrate(label):
    from django.core.management import call_command
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    call_command('migrate', interactive=False, verbosity=0, skip_checks=True)
    executor = MigrationExecutor(connection)
    executor.loader.check_consistent_history(connection)
    require(not executor.migration_plan(executor.loader.graph.leaf_nodes()), 'Pending migrations')
    applied = set(executor.loader.applied_migrations)
    project = {(app, p.stem) for app in APPS for p in (APP_DIR / app / 'migrations').glob('0*.py')}
    require(project and not (project - applied), f'Missing app migrations: {project - applied}')
    require(collation_matches(), 'Unexpected collation mismatch')
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM workspace_user_resource_permission WHERE target = 'default'")
        require(cursor.fetchone()[0] >= 3, 'Default root folder permissions missing')
        cursor.execute("SELECT count(*) FROM pg_index WHERE NOT indisvalid")
        require(cursor.fetchone()[0] == 0, 'Invalid indexes')
    print(f'PASS: {label}: {len(project)} project / {len(applied)} total migrations, '
          'no pending migrations, valid indexes, default permissions and collation.')


def seed_legacy():
    apps = stage(('application', 1), ('knowledge', 1), ('tools', 1), ('system_manage', 1))
    user = apps.get_model('users', 'User').objects.get()
    kb = apps.get_model('knowledge', 'Knowledge').objects.create(
        name='Legacy KB', desc='migration-example', embedding_model_id=MODEL_ID, user=user)
    doc = apps.get_model('knowledge', 'Document').objects.create(
        name='preserve', char_length=10, knowledge=kb, meta={'original': True})
    para = apps.get_model('knowledge', 'Paragraph').objects.create(
        content='alpha beta', document=doc, knowledge=kb)
    embedding = apps.get_model('knowledge', 'Embedding')
    for i, vector in enumerate(('[1,0,0]', '[0,1,0]')):
        embedding.objects.create(id=str(i), source_id=str(para.pk), source_type='1', document=doc,
                                 knowledge=kb, paragraph=para, embedding=vector, meta={'item': i})
    app = apps.get_model('application', 'Application').objects.create(
        name='Legacy app', model_id=MODEL_ID, user=user, clean_time=67)
    version = apps.get_model('application', 'ApplicationVersion').objects.create(
        application=app, application_name=app.name, name='version-1', user=user)
    apps.get_model('application', 'ApplicationKnowledgeMapping').objects.create(application=app, knowledge=kb)
    tool_id = str(uuid4())
    workflow = {'nodes': [{'type': 'loop-node', 'properties': {'node_data': {'loop_body': {'nodes': [
        {'type': 'tool-lib-node', 'properties': {'node_data': {'tool_lib_id': tool_id}}}
    ]}}}}]}
    flow = apps.get_model('application', 'Application').objects.create(
        name='Nested workflow', work_flow=workflow, type='WORK_FLOW', user=user)
    return dict(user=user.pk, app=app.pk, version=version.pk, flow=flow.pk, tool=tool_id,
                knowledge=kb.pk, doc=doc.pk, para=para.pk)


def check_resources(apps, sample):
    mapping = apps.get_model('system_manage', 'ResourceMapping')
    expected = {
        ('APPLICATION', str(sample['app']), 'KNOWLEDGE', str(sample['knowledge'])),
        ('APPLICATION', str(sample['app']), 'MODEL', MODEL_ID),
        ('APPLICATION', str(sample['flow']), 'TOOL', sample['tool']),
        ('KNOWLEDGE', str(sample['knowledge']), 'MODEL', MODEL_ID),
        ('KNOWLEDGE', str(sample['flow_kb']), 'TOOL', sample['tool']),
    }
    rows = list(mapping.objects.values_list('source_type', 'source_id', 'target_type', 'target_id'))
    require(('KNOWLEDGE', str(sample['flow_kb']), 'MODEL', MODEL_ID) not in rows, 'Default mode mapped as custom')
    missing = {(r[0], r[2]) for r in expected if rows.count(r) != 1}
    require(not missing, f'Missing or duplicate migrated resource references: {sorted(missing)}')


def check_sample(sample):
    from django.apps import apps
    from django.db import connection

    check_resources(apps, sample)
    require(apps.get_model('application', 'ApplicationVersion').objects.get(
        pk=sample['version']).knowledge_ids == [str(sample['knowledge'])], 'Version knowledge lost')
    require(apps.get_model('application', 'Application').objects.get(
        pk=sample['app']).file_clean_time == 67, 'File retention changed')
    require(apps.get_model('knowledge', 'Document').objects.get(
        pk=sample['doc']).meta == {'original': True, 'allow_download': True}, 'Document metadata changed')
    require(apps.get_model('knowledge', 'Paragraph').objects.get(
        pk=sample['para']).content == 'alpha beta', 'Paragraph contents changed')
    with connection.cursor() as cursor:
        cursor.execute("SELECT id, meta->>'item', embedding <=> '[1,0,0]'::vector "
                       "FROM embedding ORDER BY embedding <=> '[1,0,0]'::vector")
        require(cursor.fetchall() == [('0', '0', 0.0), ('1', '1', 1.0)], 'Vector search regression')
    require(apps.get_model('system_manage', 'WorkspaceUserRelation').objects.filter(
        workspace_id=sample['space'], user_id=sample['user']).count() == 2, 'Distinct roles not preserved')
    require(apps.get_model('system_manage', 'OperateLog').objects.filter(
        pk=sample['log'], operation_object={'source': 'legacy'}).exists(), 'Audit record changed')


def check_cleanup_refusal(sample):
    from django.db import connection, transaction
    from django.db.migrations.recorder import MigrationRecorder

    apps = stage(('application', 8))
    links = apps.get_model('application', 'ApplicationKnowledgeMapping').objects
    recorder = MigrationRecorder(connection)
    for key in ('app', 'flow'):  # duplicate link, then a late link not copied by 0005
        with transaction.atomic():
            links.create(application_id=sample[key], knowledge_id=sample['knowledge'])
            before = list(links.order_by('pk').values())
            try:
                stage(('application', 9))
            except RuntimeError as error:
                require('Duplicate or unmapped legacy knowledge links' in str(error), 'Unexpected cleanup failure')
            else:
                raise RuntimeError('Unsafe legacy cleanup did not stop')
            require(list(links.order_by('pk').values()) == before, 'Blocked upgrade changed legacy rows')
            require(not recorder.migration_qs.filter(app='application', name__startswith='0009_').exists(),
                    'Blocked upgrade incorrectly marked as applied')
            transaction.set_rollback(True)
    require(links.count() == 1, 'Original source link missing')
    print('PASS: 0009 duplicate and unmapped-link cases both rejected, source rows and history intact.')


def check_index_and_audit(sample):
    from django.db import connection, transaction

    query = (ROOT / 'scripts/check_resource_mapping_counts.sql').read_text(encoding='utf-8')
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute('SET TRANSACTION READ ONLY')
        cursor.execute(query)
        results = cursor.fetchall()
        require(results and all(not (missing or duplicate) for _, _, _, missing, duplicate in results),
                'Unexpected resource audit findings')
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("UPDATE resource_mapping SET target_id = 'synthetic-drift' "
                       "WHERE source_type = 'APPLICATION' AND source_id = %s AND target_type = 'MODEL'",
                       [str(sample['app'])])
        cursor.execute(query)
        require(sum(row[3] for row in cursor.fetchall()) == 1, 'Resource audit missed synthetic drift')
        transaction.set_rollback(True)

    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("CREATE INDEX fixture_embedding_hnsw ON embedding USING hnsw "
                       "((embedding::vector(3)) vector_cosine_ops) WHERE knowledge_id = %s", [sample['knowledge']])
        # Two rows are too few for natural index selection. This checks index usability,
        # not production planner selection or latency.
        cursor.execute('SET LOCAL enable_seqscan = off')
        cursor.execute('SET LOCAL enable_sort = off')
        search = ("SELECT id FROM embedding WHERE knowledge_id = %s "
                  "ORDER BY embedding::vector(3) <=> '[1,0,0]'::vector LIMIT 2")
        cursor.execute('EXPLAIN ' + search, [sample['knowledge']])
        require(any('fixture_embedding_hnsw' in r[0] for r in cursor.fetchall()), 'Expected HNSW index scan')
        cursor.execute(search, [sample['knowledge']])
        require(cursor.fetchall() == [('0',), ('1',)], 'Unexpected HNSW order')
        cursor.execute("SELECT indisvalid FROM pg_index WHERE indexrelid = 'embedding_search_vector_gin_idx'::regclass")
        require(cursor.fetchone() == (True,), 'Missing search GIN index')
        transaction.set_rollback(True)
    print('PASS: read-only direct-reference audit detects injected drift; GIN valid and partial HNSW ranking verified.')


def check_embedding_contract(sample):
    from common.exception.app_exception import AppApiException
    from django.db import DatabaseError, connection, transaction
    from django.test.utils import CaptureQueriesContext
    from knowledge.models import Embedding, Knowledge
    from knowledge.vector.embedding_contract import checked_batch, checked_query, persist_vectors

    kid = sample['knowledge']
    rows = Embedding.objects.filter(knowledge_id=kid)
    good = [0.0, 0.0, 1.0]
    original = dict(rows.values_list('pk', 'meta'))
    require(original == {'0': {'item': 0}, '1': {'item': 1}}, 'Wrong legacy sample')

    def new_row(key, vector):
        return Embedding(id=key, knowledge_id=kid, source_type='1', source_id=str(sample['para']),
                         document_id=sample['doc'], paragraph_id=sample['para'], embedding=vector)

    def must_reject(action):
        try:
            action()
        except AppApiException as exc:
            require(exc.code == 400 and str(exc.message), 'No actionable vector error')
            return
        raise AssertionError('Expected an explicit embedding rejection')

    with transaction.atomic():
        # Reproduce the old unconstrained-column behavior only in a rolled-back PG fixture.
        with transaction.atomic():
            new_row('legacy-bad-width', [1.0, 2.0]).save()
            with connection.cursor() as cursor:
                try:
                    with transaction.atomic():
                        cursor.execute("SELECT embedding <=> '[1,0,0]'::vector FROM embedding "
                                       "WHERE id='legacy-bad-width'")
                except DatabaseError as exc:
                    require('different vector dimensions' in str(exc), 'Unrelated PG error')
                else:
                    raise AssertionError('PostgreSQL unexpectedly accepted mixed-width cosine')
            transaction.set_rollback(True)
        with CaptureQueriesContext(connection) as queries:
            require(checked_query([kid], good) == good, 'Legacy metadata compatibility')
        require(len(queries) == 1, 'Vector guard should issue one batched query')
        for vector in ([], [0, 0, 0], [1, float('nan'), 0], [float('inf')], [0, 1]):
            must_reject(lambda: checked_query([kid], vector))
        must_reject(lambda: checked_batch([good], 2))
        must_reject(lambda: checked_batch([good, [1, 0]], 2))
        must_reject(lambda: persist_vectors([new_row('bad-width', [1, 2])], lambda: False))
        require(rows.count() == 2, 'Rejected write persisted a bad vector')
        persist_vectors([new_row('new', good)], lambda: False)
        meta = rows.get(pk='new').meta
        require(meta == {'model_id': MODEL_ID, 'provider': 'model_local_provider',
                         'model': 'fixture', 'dim': 3}, 'Unexpected metadata keys or values')
        require(dict(rows.exclude(pk='new').values_list('pk', 'meta')) == original, 'Legacy data was modified')
        rows.exclude(pk='new').delete()
        rows.filter(pk='new').update(meta={**meta, 'model': 'different-fixture-same-width'})
        must_reject(lambda: checked_query([kid], good))
        rows.filter(pk='new').update(meta={})
        require(checked_query([kid], good) == good, 'Empty legacy metadata rejected')
        Knowledge.objects.filter(pk=kid).update(embedding_model_id=None)
        must_reject(lambda: checked_query([kid], good))
        transaction.set_rollback(True)
    require(dict(rows.values_list('pk', 'meta')) == original, 'Fixture did not roll back')
    print('PASS: bare PG mismatch reproduced then rolled back; invalid/mismatched vectors refused, '
          'one query per compatibility check, metadata persisted, both legacy rows untouched.')


def check_concurrent_index_build(sample):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from django.db import connection, connections
    from knowledge.vector.index_ops import maintain_knowledge_index

    kid = sample['knowledge']
    expected_db = connection.settings_dict['NAME']
    index = f'embedding_hnsw_idx_{kid}'
    group = Barrier(4, timeout=10)

    def run(drop):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_database()")
                require(cursor.fetchone() == (expected_db,), 'Worker is on the wrong fixture database')
                cursor.execute("SET statement_timeout = '12s'")
            group.wait()
            maintain_knowledge_index(kid, drop=drop)
        finally:
            connections.close_all()

    for drop in (False, True):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(run, [drop] * 4))
        with connection.cursor() as cursor:
            cursor.execute("SELECT i.indisvalid, i.indisready, pg_get_indexdef(i.indexrelid) "
                           "FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                           "WHERE i.indrelid = 'embedding'::regclass AND c.relname = %s", [index])
            rows = cursor.fetchall()
            if drop:
                require(not rows, 'Concurrent cleanup left an index')
            else:
                require(len(rows) == 1 and rows[0][:2] == (True, True)
                        and 'USING hnsw' in rows[0][2] and str(kid) in rows[0][2], 'Invalid partial HNSW index')
            cursor.execute("SELECT count(*) FROM embedding WHERE knowledge_id = %s", [kid])
            require(cursor.fetchone() == (2,), 'Index DDL changed stored embeddings')
    print('PASS: four simultaneous HNSW creators, then four droppers; one valid index, no leftover, vectors intact.')


def upgrade():
    sample = seed_legacy()
    legacy = stage(('knowledge', 7), ('application', 3), ('system_manage', 4))
    kb = legacy.get_model('knowledge', 'Knowledge').objects.create(name='Flow KB', desc='legacy', type=4)
    legacy.get_model('knowledge', 'KnowledgeWorkflow').objects.create(
        knowledge_id=kb.pk, work_flow={'nodes': [{'type': 'ai-chat-node', 'properties': {'node_data': {
            'tool_ids': [sample['tool'], sample['tool']], 'model_id': MODEL_ID, 'model_id_type': 'default',
        }}}]})
    sample['flow_kb'] = kb.pk
    apps = stage(('system_manage', 5))
    check_resources(apps, sample)
    check_cleanup_refusal(sample)
    apps = stage(('system_manage', 9))
    space = apps.get_model('system_manage', 'Workspace').objects.create(name='fixture')
    for role in ('USER', 'WORKSPACE_MANAGE'):
        apps.get_model('system_manage', 'WorkspaceUserRelation').objects.create(
            workspace=space, user_id=sample['user'], role=role)
    log = apps.get_model('system_manage', 'OperateLog').objects.create(
        menu='fixture', operation_object={'source': 'legacy'}, workspace_id=str(space.pk))
    sample.update(space=space.pk, log=log.pk)
    full_migrate('legacy upgrade')
    check_sample(sample)
    check_index_and_audit(sample)
    check_embedding_contract(sample)
    check_concurrent_index_build(sample)
    stage(('system_manage', 9))
    full_migrate('reapply admin schema')
    check_sample(sample)
    print('PASS: cross-app resource links, nested workflow, publication, file retention, document, '
          'paragraph, vector cosine ranking, two roles and audit survived upgrade and admin rollback/reapply.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--download-pgvector', action='store_true', help='Download only the SHA256-pinned conda package')
    source.add_argument('--pgvector-package', type=Path, help='Local copy of ' + PACKAGE)
    args = parser.parse_args()
    if args.download_pgvector:
        with urllib.request.urlopen('https://conda.anaconda.org/conda-forge/win-64/' + PACKAGE, timeout=20) as response:
            package = response.read(SIZE + 1)
    else:
        with args.pgvector_package.open('rb') as stream:
            package = stream.read(SIZE + 1)
    with vector_cluster(package) as (db, data):
        from django.db import connections

        try:
            name = second_database(db, data)
            configure(db, data)
            prepare_database(db['NAME'], data, db['PORT'])
            require(not collation_matches(), 'Expected a simulated ICU mismatch')
            full_migrate('clean install pgvector 0.8.3')
            prepare_database(name, data, db['PORT'])
            upgrade()
        finally:
            if settings.configured:
                connections.close_all()


if __name__ == '__main__':
    main()
