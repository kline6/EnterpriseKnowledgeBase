"""Additional live checks, exclusively for a fresh, disposable local Kline stack.

Run only before any interactive session. The default login title is temporarily
changed and restored. Never opens an identity provider, SMTP or model connection.
"""
import argparse
import getpass
import secrets
import sys

from verify_live_system_data import Acceptance, cleanup, granted, only, require

ROLE = 'ROLE:READ'
USER = 'USER_MANAGEMENT:READ'


def test_display_and_sign_in(run, admin):
    current = admin.get('display/info')
    require(current.get('title') == 'Kline', 'Expected a fresh, disposable default display')
    title = 'Kline ' + run.prefix
    try:
        admin.call('PUT', 'display/update', {'title': title})
        run.verify(admin.get('display/info') == {**current, 'title': title}, 'isolated display title round trip')
    finally:
        # Avoid overriding a concurrent operator's change.
        if admin.get('display/info').get('title') == title:
            admin.call('PUT', 'display/update', {'title': current['title']})
    run.verify(admin.get('display/info') == current, 'full original display restored')
    require(admin.get('auth/setting')['oidc_enabled'] is False, 'Expected unconfigured SSO')
    run.verify(not admin.call('GET', 'login/oidc/start', access=True), 'unconfigured SSO is unavailable')
    run.verify(admin.get('email_setting') == {}, 'no email configuration; SMTP not contacted')


def create_member(run, admin):
    name = run.prefix + 'Local'
    secret = 'Aa7!' + secrets.token_hex(6)
    uid = run.create(admin, 'user_manage', {
        'username': name, 'nick_name': name, 'email': name + '@example.invalid', 'source': 'LOCAL',
        'encrypted': True, 'password': admin.encrypt(secret), 'defaultPermission': 'NOT_AUTH',
    })
    return uid, name, secret


def test_directory(run, admin):
    uid, name, secret = create_member(run, admin)
    role = run.create(admin, 'system/role', {'role_name': run.prefix + 'Reader', 'role_type': 'USER'})
    path = 'system/role/' + role
    user_path = 'user_manage/' + uid
    administrator = admin.get('user/profile')
    tree = admin.get(path + '/permission')
    choices = [p for module in tree for feature in module['children'] for p in feature['permission']]
    run.verify(len(choices) == 2 and {p['id'] for p in choices} == {ROLE, USER} and not granted(tree),
               'no automatic grants; exactly two supported directory choices')

    def apply(*selected):
        admin.post(path + '/permission', [{'id': x['id'], 'enable': x['id'] in selected} for x in choices])
        run.verify(granted(admin.get(path + '/permission')) == set(selected), 'directory choices persisted')

    with run.signed_in(name, secret) as member:
        base_roles = set(member.me['role'])
        baseline = set(member.me['permissions'])
        require(base_roles == {'USER', 'USER:/WORKSPACE/default'} and not {ROLE, USER}.intersection(baseline),
                'Expected an ordinary synthetic identity')

        def expect(label, *expected):
            profile = member.get('user/profile')
            run.verify(set(profile['role']) == base_roles and set(profile['permissions']) == baseline.union(expected),
                       label + ': same identity, only explicit grants')
            run.verify(member.call('GET', 'system/role', access=True) == (ROLE in expected),
                       label + ': role directory')
            run.verify(member.call('GET', user_path, access=True) == (USER in expected),
                       label + ': user directory')
            run.verify(not member.call('GET', 'system/workspace', access=True), label + ': no workspace administration')

        expect('new member')
        admin.post(path + '/add_member', {'members': [{'user_ids': [uid], 'workspace_ids': ['default']}]})
        relation = only(admin.get(path + '/user_list/1/20', username=name)['records'], 'missing member')
        expect('empty policy')
        apply(ROLE)
        expect('role only', ROLE)
        visible = only([r for r in member.get('system/role')['custom_role'] if r['id'] == role], 'role not visible')
        run.verify(visible['local_policy'] == 'directory_v1' and visible['user_count'] == 1,
                   'read-only view of approved role and member count')
        apply(USER)
        expect('changed to user directory', USER)
        listing = only(member.get('user_manage/1/20', username=name)['records'], 'user not visible')
        allowed = {'id', 'username', 'email', 'phone', 'is_active', 'role', 'nick_name', 'create_time',
                   'update_time', 'source', 'role_name', 'role_setting', 'role_workspace'}
        run.verify(set(listing) <= allowed and listing['id'] == uid and listing['email'] == name + '@example.invalid',
                   'directory identity and contact fields only')
        # The normal user-management update, targeting the test account, must remain unavailable.
        run.verify(not member.call('PUT', user_path, {'nick_name': name}, access=True), 'read cannot update accounts')
        apply(ROLE, USER)
        expect('both directories', ROLE, USER)
        apply()
        expect('policy cleared')
        apply(ROLE)
        expect('role restored', ROLE)
        admin.call('DELETE', path + '/remove_member/' + relation['user_relation_id'])
        expect('assignment removed')
        admin.post('user_manage/batch/add_role', {'ids': [uid], 'role_ids': [role], 'is_append': True})
        expect('explicit batch assignment', ROLE)
        run.remove(admin, path)
        expect('assigned role deleted')
    run.verify(admin.get('user/profile') == administrator, 'administrator unchanged')
    run.remove(admin, user_path)
    run.verify(admin.get('user_manage/1/20', username=name)['total'] == 0, 'member removed')
    print('Same-session update, removal, reassignment, deletion, and base roles checked.')


def exercise_directory(port, username, password):
    require(username.lower() not in ('admin', 'administrator', 'root') and bool(password),
            'A dedicated disposable local administrator is required')
    run = Acceptance(port)
    with run.signed_in(username, password) as admin:
        require('ADMIN' in admin.me['role'], 'Use only the disposable QA administrator')
        try:
            test_display_and_sign_in(run, admin)
            test_directory(run, admin)
        finally:
            cleanup(run, admin)
    print(f'Directory HTTP requests={run.requests}, checks={run.checked}, failures={len(run.failures)}, '
          f'unconfirmed cleanup={len(run.owned)}')
    return int(bool(run.failures or run.owned))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--disposable', action='store_true', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--username', required=True)
    args = parser.parse_args()
    secret = getpass.getpass() if sys.stdin.isatty() else sys.stdin.readline().rstrip('\r\n')
    raise SystemExit(exercise_directory(args.port, args.username, secret))
