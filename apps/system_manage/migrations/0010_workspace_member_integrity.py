"""Stop on inconsistent legacy memberships; never silently merge or remove a row."""
import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Count


def check_memberships(apps, schema_editor):
    connection = schema_editor.connection
    alias = connection.alias
    if connection.vendor == 'postgresql':
        # Avoid waiting indefinitely behind live writes during this atomic upgrade.
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '5s'")
    memberships = apps.get_model('system_manage', 'WorkspaceUserRelation').objects.using(alias)
    spaces = apps.get_model('system_manage', 'Workspace').objects.using(alias)
    users = apps.get_model('users', 'User').objects.using(alias)
    problems = []
    if memberships.values('workspace_id', 'user_id', 'role').annotate(n=Count('pk')).filter(n__gt=1).exists():
        problems.append('duplicate (workspace_id, user_id, role)')
    if memberships.exclude(workspace_id__in=spaces.values('pk')).exists():
        problems.append('orphan workspace_id')
    if memberships.exclude(user_id__in=users.values('pk')).exists():
        problems.append('orphan user_id')
    if problems:
        raise RuntimeError(
            'Migration 0010 stopped without changing workspace_user_relation: '
            + ', '.join(problems)
            + '. Back up the database, review the affected memberships with the owner, then retry.'
        )


class Migration(migrations.Migration):
    dependencies = [
        ('system_manage', '0009_workspace_workspaceuserrelation'),
        ('users', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(check_memberships, reverse_code=migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='workspaceuserrelation',
            constraint=models.UniqueConstraint(fields=('workspace', 'user', 'role'), name='workspace_member_role_uniq'),
        ),
        migrations.AlterField(
            model_name='workspaceuserrelation',
            name='workspace',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                    to='system_manage.workspace', verbose_name='工作空间'),
        ),
        migrations.AlterField(
            model_name='workspaceuserrelation',
            name='user',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                    to='users.user', verbose_name='用户'),
        ),
    ]
