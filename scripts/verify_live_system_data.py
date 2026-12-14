"""Data-level acceptance against an explicitly disposable, loopback Kline deployment.

This writes only synthetic test entities, exercises the normal admin API, and
deletes only records whose IDs were returned by this run. The audit trail stays.
The test account password is read via the console or stdin; never pass it in argv.
Do not use against a preview adapter, live database or production deployment.
"""
import argparse
import base64
import getpass
import io
import json
import secrets
import sys
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID

import requests
from Crypto.Cipher import PKCS1_v1_5
from Crypto.PublicKey import RSA
from openpyxl import load_workbook


def require(condition, label):
    if not condition:
        raise AssertionError(label)


def only(rows, label):
    require(len(rows) == 1, label)
    return rows[0]


class Acceptance:
    def __init__(self, port):
        if not 1024 < port <= 65535 or port in (2066, 5345, 8000, 8080, 10902):
            raise ValueError('Only a dedicated disposable loopback port may be used')
        self.base = f'http://127.0.0.1:{port}/admin/api/'
        self.prefix = 'qaadm' + secrets.token_hex(5)
        self.requests = 0
        self.owned = []
        self.failures = []
        self.checked = 0

    def verify(self, condition, name):
        self.checked += 1
        if not condition:
            print('FAIL:', name, flush=True)
            self.failures.append(name)

    def create(self, admin, route, body):
        entity = admin.post(route, body)
        field = next(key for key in ('username', 'role_name', 'name') if key in body)
        require(entity[field] == body[field] and entity[field].startswith(self.prefix),
                f'{route}: unexpected owner or name')
        key = str(UUID(entity['id']))
        self.owned.append(f'{route}/{key}')
        return key

    def remove(self, admin, route):
        require(route in self.owned, 'Refusing to remove an unowned record')
        result = admin.call('DELETE', route)
        # Tool deletion returns JSON null. Its two list views are checked separately.
        require(result is True or (route.startswith('workspace/default/tool/') and result is None),
                'Deletion not confirmed: ' + route)
        self.owned.remove(route)

    @contextmanager
    def signed_in(self, username, password):
        with requests.Session() as session:
            session.trust_env = False
            client = Client(self, session)
            config = client.get('profile')
            require(config.get('edition') == 'KLINE' and config.get('product') == 'Kline',
                    'Not the expected Kline deployment')
            client.public = config['rsa']
            data = {'username': username, 'password': password, 'captcha': ''}
            login = client.post('user/login', {'username': username, 'encryptedData': client.encrypt(json.dumps(data))})
            session.headers['Authorization'] = 'Bearer ' + login['token']
            try:
                client.me = client.get('user/profile')
                require(client.me['username'] == username and client.me['source'] == 'LOCAL', 'Wrong test identity')
                yield client
            finally:
                require(client.post('user/logout') is True, 'Logout failed')


class Client:
    def __init__(self, run, session):
        self.run = run
        self.session = session

    def encrypt(self, value):
        ciphertext = PKCS1_v1_5.new(RSA.import_key(self.public)).encrypt(value.encode())
        return base64.b64encode(ciphertext).decode()

    def call(self, method, route, data=None, params=None, *, access=False, export=False):
        self.run.requests += 1
        response = self.session.request(method, self.run.base + route, json=data, params=params,
                                        timeout=25, allow_redirects=False)
        if access and response.status_code == 403:
            return False
        require(response.status_code == 200, f'{method} {route}: HTTP {response.status_code}')
        if export:
            require('spreadsheetml.sheet' in response.headers.get('Content-Type', ''), 'Expected XLSX response')
            return response.content
        require('application/json' in response.headers.get('Content-Type', ''), f'{route}: expected JSON')
        envelope = response.json()
        code = envelope.get('code')
        if access and code == 403:
            return False
        require(code == 200, f'{method} {route}: unexpected business code {code}')
        return True if access else envelope.get('data')

    def get(self, route, **params):
        return self.call('GET', route, params=params)

    def post(self, route, data=None):
        return self.call('POST', route, data)


def verify_groups(run, admin):
    name = run.prefix + 'Group'
    group = run.create(admin, 'system/group', {'name': name})
    chat_name = run.prefix + 'Chat'
    chat = run.create(admin, 'system/chat_user', {
        'username': chat_name, 'nick_name': chat_name, 'encrypted': True,
        'password': admin.encrypt('Aa7!' + secrets.token_hex(6)), 'user_group_ids': [],
    })
    chat_path = 'system/chat_user/' + chat
    admin.call('PUT', chat_path, {'nick_name': chat_name + 'Updated', 'is_active': False})
    updated = only(admin.get('system/chat_user/user_manage/1/20', username=chat_name)['records'],
                   'chat account edit')
    run.verify(updated['nick_name'] == chat_name + 'Updated' and not updated['is_active'],
               'chat account update and deactivate')
    admin.call('PUT', chat_path, {'is_active': True})
    path = 'system/group/' + group
    for _ in range(2):
        admin.post(path + '/add_member', {'user_ids': [chat]})
    updated = admin.post('system/group', {'id': group, 'name': name + 'New'})
    run.verify(updated['id'] == group, 'group rename keeps identity')
    listing = only([x for x in admin.get('system/group') if x['id'] == group], 'group missing')
    run.verify(listing['user_count'] == 1 and listing['name'] == name + 'New', 'one membership after duplicate add')
    row = only(admin.get(path + '/user_list/1/20', username=chat_name)['records'], 'group membership')
    run.verify(row['user_id'] == chat and row['group_id'] == group, 'member IDs match')
    details = only(admin.get('system/chat_user/user_manage/1/20', username=chat_name)['records'], 'chat account')
    run.verify(details['user_group_names'] == [name + 'New'] and details['is_active'],
               'reverse membership reflects rename and reactivation')
    admin.post(path + '/remove_member', {'group_relation_ids': [row['user_group_relation_id']]})
    run.verify(admin.get(path + '/user_list/1/20')['total'] == 0, 'group empty after remove')
    run.remove(admin, 'system/chat_user/' + chat)
    run.remove(admin, path)
    run.verify(not admin.get('system/chat_user/user_manage/1/20', username=chat_name)['records'],
               'chat account deleted')
    run.verify(all(x['id'] != group for x in admin.get('system/group')), 'group deleted')
    print('Checked: chat user, group create/rename, duplicate add, reverse lookup, remove, delete', flush=True)
    return group


def granted(tree):
    return {p['id'] for m in tree for feature in m['children'] for p in feature['permission'] if p['enable']}


def verify_users(run, admin):
    name = run.prefix + 'User'
    password = 'Aa7!' + secrets.token_hex(6)
    uid = run.create(admin, 'user_manage', {
        'username': name, 'nick_name': name, 'email': name + '@example.invalid', 'source': 'LOCAL',
        'encrypted': True, 'password': admin.encrypt(password), 'defaultPermission': 'NOT_AUTH',
    })
    check(run, verify_resources, admin, uid)
    check(run, verify_application, admin, uid, name, password)
    profile = 'user_manage/' + uid
    admin.call('PUT', profile, {'nick_name': name + 'New', 'is_active': False})
    row = only(admin.get('user_manage/1/20', username=name, is_active='false')['records'], 'updated account missing')
    run.verify(row['id'] == uid and row['nick_name'] == name + 'New' and not row['is_active'],
               'inactive account filter and persisted name')
    admin.call('PUT', profile, {'is_active': True})
    run.verify(admin.get(profile)['is_active'] is True, 'reactivated account')
    with run.signed_in(name, password) as member:
        require('USER' in member.me['role'] and 'ADMIN' not in member.me['role'], 'Expected ordinary member')
        run.verify(not member.call('GET', 'system/role', access=True), 'no role access before assignment')
        for language in ('en-US', 'zh-CN', 'en-US'):
            member.post('user/language', {'language': language})
            run.verify(member.get('user/profile')['language'] == language, 'personal language: ' + language)
    print('Checked: encrypted user creation, activation, personal language round trip, baseline access', flush=True)

    role_name = run.prefix + 'Role'
    role = run.create(admin, 'system/role', {'role_name': role_name, 'role_type': 'USER'})
    role_root = 'system/role/' + role
    renamed = admin.post('system/role', {'role_id': role, 'role_name': role_name + 'New'})
    run.verify(renamed['id'] == role, 'role rename keeps identity')
    permission = 'ROLE:READ'
    tree = admin.get(role_root + '/permission')
    options = [{'id': p['id'], 'enable': p['id'] == permission}
               for module in tree for child in module['children'] for p in child['permission']]
    require(any(x['enable'] for x in options), 'Role read option missing')
    print('Permission modules, entries, distinct IDs:', len(tree), len(options), len({x['id'] for x in options}))
    admin.post(role_root + '/permission', options)
    run.verify(granted(admin.get(role_root + '/permission')) == {permission}, 'exact custom role policy readback')
    for _ in range(2):
        admin.post(role_root + '/add_member', {'members': [{'user_ids': [uid], 'workspace_ids': []}]})
    relation = only(admin.get(role_root + '/user_list/1/20', username=name)['records'], 'role membership')
    run.verify(relation['user_id'] == uid and relation['role_id'] == role, 'one custom role member after duplicate add')
    row = only(admin.get('user_manage/1/20', username=name)['records'], 'role detail')
    run.verify(role_name + 'New' in row['role_name'] and row['role'] == 'USER', 'custom role label, base unchanged')

    workspace_name = run.prefix + 'Space'
    wid = run.create(admin, 'system/workspace', {'name': workspace_name})
    workspace = 'system/workspace/' + wid
    renamed = admin.post('system/workspace', {'id': wid, 'name': workspace_name + 'New'})
    run.verify(renamed['id'] == wid, 'workspace rename keeps identity')
    additions = [admin.post(workspace + '/add_member', [{'user_ids': [uid], 'role_ids': [role]}]) for _ in range(2)]
    run.verify(additions == [1, 0], 'idempotent workspace membership')
    seat = only(admin.get(workspace + '/user_list/1/20', username=name)['records'], 'workspace member')
    run.verify(seat['user_id'] == uid and seat['role_id'] == role and seat['role_name'] == role_name + 'New',
               'workspace member ID and custom role')
    listing = only([x for x in admin.get('system/workspace') if x['id'] == wid], 'workspace missing')
    run.verify(listing['user_count'] == 1 and listing['name'] == workspace_name + 'New', 'workspace persisted count')
    with run.signed_in(name, password) as member:
        run.verify(member.me['language'] == 'en-US', 'language survives new login')
        run.verify(wid in {x['id'] for x in member.get('workspace/by_user')}, 'added workspace is visible')
        effective = member.call('GET', 'system/role', access=True)
        in_profile = permission in member.me['permissions']
        run.verify(effective and in_profile, 'assigned ROLE:READ effective on next login')
        run.verify(not member.call('GET', 'system/workspace', access=True), 'unrelated admin action still denied')
        print('Role policy persisted; effective profile/API:', in_profile, effective, flush=True)

    admin.post(workspace + '/remove_member/' + seat['user_relation_id'])
    admin.call('DELETE', role_root + '/remove_member/' + relation['user_relation_id'])
    run.verify(admin.get(workspace + '/user_list/1/20')['total'] == 0, 'workspace member removed')
    run.verify(admin.get(role_root + '/user_list/1/20')['total'] == 0, 'role member removed')
    with run.signed_in(name, password) as member:
        run.verify(wid not in {x['id'] for x in member.get('workspace/by_user')}, 'removed workspace no longer visible')
        run.verify(not member.call('GET', 'system/role', access=True), 'no role access after removal')
    require(admin.get(workspace + '/check')['can_delete'] is True, 'nonempty or unchecked workspace')
    run.remove(admin, workspace)
    run.remove(admin, role_root)
    run.remove(admin, profile)
    run.verify(all(x['id'] != wid for x in admin.get('system/workspace')), 'workspace deleted')
    run.verify(all(x['id'] != role for x in admin.get('system/role')['custom_role']), 'role deleted')
    run.verify(not admin.get('user_manage/1/20', username=name)['records'], 'synthetic user deleted')
    print('Checked: role, workspace, custom membership and cleanup with fresh logins', flush=True)
    return role, wid


def verify_application(run, admin, uid, username, password):
    """The unpublished application has no model, tools, traffic or external knowledge."""
    title = run.prefix + 'Draft'
    collection = 'workspace/default/application'
    app = run.create(admin, collection, {
        'name': title, 'desc': 'Kline-only QA draft', 'folder_id': 'default', 'type': 'SIMPLE',
        'model_id': None, 'dialogue_number': 0, 'prologue': 'QA', 'knowledge_id_list': [],
        'knowledge_setting': {'top_n': 1, 'similarity': 0.6, 'max_paragraph_char_number': 1000,
                              'search_mode': 'keywords', 'no_references_setting': {
                                  'status': 'designated_answer', 'value': 'Not published'}},
        'model_setting': {'no_references_prompt': 'Not published'}, 'problem_optimization': False,
    })
    route = collection + '/' + app
    rights = f'workspace/default/user_resource_permission/user/{uid}/resource/APPLICATION'
    inverse = f'workspace/default/resource_user_permission/resource/{app}/resource/APPLICATION/1/20'
    page = admin.get('system/resource/application/1/20', name=title)
    summary = only(page['records'], 'application resource summary')
    run.verify(summary['id'] == app and summary['name'] == title and not summary['is_publish'],
               'unpublished application resource, exact identity')
    for position, state in enumerate(('NOT_AUTH', 'VIEW', 'MANAGE', 'NOT_AUTH')):
        visible = state != 'NOT_AUTH'
        if position:
            update = [{'target_id': app, 'permission': state}]
            run.verify(admin.call('PUT', rights, update) == update, 'permission write: ' + state)
        row = only(admin.get(rights, name=title), 'application permission lookup')
        run.verify(row['id'] == app and row['permission'] == state, 'user-side permission readback: ' + state)
        inverse_row = only(admin.get(inverse, username=username)['records'], 'application member permission lookup')
        run.verify(inverse_row['id'] == uid and inverse_row['permission'] == state,
                   'resource-side permission readback: ' + state)
        with run.signed_in(username, password) as member:
            rows = member.get(collection + '/1/20', name=title)['records']
            run.verify([item['id'] for item in rows] == ([app] if visible else []), 'member list: ' + state)
            permission = f'APPLICATION:READ:/WORKSPACE/default/APPLICATION/{app}'
            run.verify((permission in member.me['permissions']) == visible, 'profile read permission: ' + state)
            edit = f'APPLICATION:READ+EDIT:/WORKSPACE/default/APPLICATION/{app}'
            run.verify((edit in member.me['permissions']) == (state == 'MANAGE'), 'profile edit permission: ' + state)
            if visible:
                detail = member.get(route)
                run.verify(detail['id'] == app and detail['name'] == title, 'member detail: ' + state)
            if state == 'MANAGE':
                member.call('PUT', route, {'desc': 'Checked by synthetic member'})
                run.verify(admin.get(route)['desc'] == 'Checked by synthetic member',
                           'administrator sees the delegated draft edit')
        print('Checked: application grants', state, 'ordinary member list size', len(rows), flush=True)
    run.remove(admin, route)
    run.verify(admin.get('system/resource/application/1/20', name=title)['total'] == 0,
               'draft application removed')
    run.verify(admin.get(rights, name=title) == [], 'no application grant after removal')


def verify_tool_alias(run, admin):
    # A disabled comment-only placeholder. Never execute, debug, publish or connect a tool.
    title = run.prefix + 'Pending'
    collection = 'workspace/default/tool'
    tool = run.create(admin, collection, {
        'name': title, 'desc': 'Local empty draft', 'folder_id': 'default',
        'code': '# Reserved for the disposable admin test', 'is_active': False,
        'input_field_list': [], 'init_field_list': [],
    })
    detail = admin.get(collection + '/' + tool)
    run.verify(detail['workspace_id'] == 'default' and detail['scope'] == 'WORKSPACE' and
               detail['is_active'] is False, 'inactive placeholder is workspace-local')
    lists = ['system/resource/tool/1/20', 'system/shared/tool/1/20']
    for path in lists:
        item = only(admin.get(path, name=title)['records'], 'alias does not list the test draft')
        run.verify(item['id'] == tool and item['name'] == title, 'same local tool identity: ' + path)
    run.remove(admin, collection + '/' + tool)
    for path in lists:
        run.verify(admin.get(path, name=title)['total'] == 0, 'alias reflects draft removal: ' + path)
    print('Compared tool aliases against one default-workspace draft; no cross-workspace grant made', flush=True)


def verify_settings(run, admin):
    login = admin.get('login/auth/setting')
    managed = admin.get('auth/setting')
    run.verify(login['login_methods'] == managed['login_methods'] == ['LOCAL'] and
               managed['oidc_enabled'] is False, 'unconfigured OIDC and LOCAL login agree')
    run.verify([item['value'] for item in admin.get('chat_user/auth/types')] == ['LOCAL'], 'chat sign-in types')
    run.verify(admin.get('email_setting') == {}, 'fresh disposable mail settings are empty')
    theme = admin.get('display/info')
    run.verify(bool(theme.get('title')) and 'theme' in theme, 'public display title and theme')
    print('Checked: login settings and theme readback, no global writes', flush=True)


def verify_resources(run, admin, uid):
    for kind in ('application', 'knowledge', 'tool', 'model'):
        page = admin.get(f'system/resource/{kind}/1/20', name=run.prefix)
        run.verify(page['records'] == [] and page['total'] == 0, 'resource negative filter: ' + kind)
        auth = admin.get(f'workspace/default/user_resource_permission/user/{uid}/resource/{kind.upper()}',
                         name=run.prefix)
        run.verify(isinstance(auth, list) and all(row.get('permission') in
                                                ('NOT_AUTH', 'ROLE', 'VIEW', 'MANAGE', None) for row in auth),
                   'permission list for own test user: ' + kind)
        if kind != 'application':
            path = f'system/shared/{kind}' + ('' if kind == 'model' else '/1/20')
            shared = admin.get(path, name=run.prefix)
            records = shared if isinstance(shared, list) else shared['records']
            run.verify(records == [], 'shared negative filter: ' + kind)
        print('Checked: filtered lists for', kind, 'not proof of cross-workspace sharing', flush=True)


def verify_logs(run, admin, group, role, wid):
    actor = {'user': admin.me['id'], 'status': '200'}
    params = dict(actor, menu=json.dumps(['workspace']), workspace_ids=json.dumps([wid]))
    page = admin.get('operate_log/1/50', **params)
    logs = page['records']
    expected = ['创建', '修改', '添加成员', '添加成员', '移除成员', '删除']
    actual = [r['operate'] for r in reversed(logs)]
    print('Workspace audit:', actual, flush=True)
    run.verify(actual == expected and page['total'] == len(expected), 'workspace audit action sequence')
    require(bool(logs), 'No scoped audit trail')
    run.verify(all(row['user']['id'] == admin.me['id'] and row['user']['username'] == admin.me['username']
                   and row['workspace_id'] == wid and row['menu'] == 'workspace' and row['status'] == 200
                   for row in logs), 'workspace audit: actor, workspace, menu and status')
    times = [datetime.strptime(row['operate_time'], '%Y-%m-%d %H:%M:%S') for row in logs]
    run.verify(times == sorted(times, reverse=True), 'audit timestamps newest first')
    params.update(start_time=times[-1].date().isoformat(), end_time=times[0].date().isoformat())
    run.verify(admin.get('operate_log/1/50', **params)['records'] == logs, 'inclusive audit day range')
    run.verify(admin.get('operate_log/2/2', **params)['records'] == logs[2:4], 'audit page 2 content')
    run.verify(admin.get('operate_log/1/50', **dict(params, status='500'))['total'] == 0,
               'no failed workspace operations')
    response = admin.call('POST', 'operate_log/export/', params=params, export=True)
    workbook = load_workbook(io.BytesIO(response), read_only=True, data_only=False)
    try:
        rows = [[v if v is not None else '' for v in row] for row in workbook.active.values]
        run.verify(rows[0] == ['模块', '操作', '对象', '用户', '工作空间', '状态', 'IP', '操作时间'], 'audit XLSX header')
        expected_rows = [[r['menu_label'], r['operate'], r['operation_object'].get('name', ''),
                          r['user']['username'], r['workspace_name'], str(r['status']), r['ip_address'],
                          r['operate_time']] for r in logs]
        run.verify(expected_rows == rows[1:], 'every exported audit cell matches JSON')
        print('Audit XLSX:', len(rows) - 1, 'records, 8 columns', flush=True)
    finally:
        workbook.close()
    for menu, key, actions in [
            ('group', group, ['创建', '添加成员', '添加成员', '修改', '移除成员', '删除']),
            ('role', role, ['创建', '修改', '修改', '添加成员', '添加成员', '移除成员', '删除'])]:
        if not key:
            continue
        history = admin.get(f'operate_log/1/{len(actions)}', **actor, menu=json.dumps([menu]))['records']
        # One administrator is reserved per run; constrain to its expected operation count and IDs.
        scoped = list(reversed(history[:len(actions)]))
        require(len(scoped) == len(actions), menu + ' audit event count')
        run.verify(all(key in item['details']['path'] or item['details']['path'].endswith('/' + menu)
                       for item in scoped) and key in scoped[-1]['details']['path'], menu + ' audit identity')
        actual = [item['operate'] for item in scoped]
        print(menu, 'audit:', actual, flush=True)
        run.verify(actual == actions, menu + ' actions reflect edits and membership changes')
        original = run.prefix + menu.capitalize()
        run.verify(scoped[0]['operation_object'].get('name') == original and
                   any(item['operation_object'] == {'id': key, 'name': original + 'New'} for item in scoped),
                   menu + ' audit object names and renamed ID')


def cleanup(run, admin):
    for route in reversed(run.owned[:]):
        try:
            if route.startswith('system/workspace/'):
                require(admin.get(route + '/check')['can_delete'] is True, 'refusing unsafe deletion')
            run.remove(admin, route)
        except Exception as exc:
            run.verify(False, 'cleanup ' + route + ' ' + type(exc).__name__)


def check(run, fn, *args):
    try:
        return fn(run, *args)
    except Exception as exc:
        where = exc.__traceback__
        while where.tb_next is not None:
            where = where.tb_next
        label = (str(exc) if isinstance(exc, (AssertionError, KeyError)) else type(exc).__name__)
        run.verify(False, f'{fn.__name__} line {where.tb_lineno}: {label}')


def exercise(port, username, password):
    require(username.lower() not in ('admin', 'administrator', 'root') and bool(password),
            'Only a dedicated synthetic administrator may run this suite')
    run = Acceptance(port)
    print('Isolated admin run', run.prefix, flush=True)
    with run.signed_in(username, password) as admin:
        require('ADMIN' in admin.me['role'], 'Use only the disposable QA administrator')
        try:
            check(run, verify_settings, admin)
            check(run, verify_tool_alias, admin)
            group = check(run, verify_groups, admin)
            outcome = check(run, verify_users, admin)
            if outcome:
                check(run, verify_logs, admin, group, *outcome)
        finally:
            cleanup(run, admin)
    print(f'HTTP requests={run.requests}, checks={run.checked}, failures={len(run.failures)}, '
          f'unconfirmed cleanup={len(run.owned)}', flush=True)
    return int(bool(run.failures or run.owned))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--disposable', action='store_true', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--username', required=True)
    args = parser.parse_args()
    secret = getpass.getpass() if sys.stdin.isatty() else sys.stdin.readline().rstrip('\r\n')
    raise SystemExit(exercise(args.port, args.username, secret))
