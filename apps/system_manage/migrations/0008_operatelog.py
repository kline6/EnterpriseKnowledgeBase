from django.db import migrations, models
import uuid


class Migration(migrations.Migration):

    dependencies = [
        ('system_manage', '0007_pluginsetting_role_roleuserrelation'),
    ]

    operations = [
        migrations.CreateModel(
            name='OperateLog',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False, verbose_name='ID')),
                ('menu', models.CharField(default='', max_length=64, verbose_name='模块标识')),
                ('menu_label', models.CharField(default='', max_length=64, verbose_name='模块名称')),
                ('operate', models.CharField(default='', max_length=128, verbose_name='操作')),
                ('operation_object', models.JSONField(default=dict, verbose_name='操作对象')),
                ('user_id', models.CharField(default='', max_length=64, verbose_name='用户ID')),
                ('user_name', models.CharField(default='', max_length=128, verbose_name='用户名')),
                ('workspace_id', models.CharField(default='default', max_length=64, verbose_name='工作空间ID')),
                ('workspace_name', models.CharField(default='default', max_length=64, verbose_name='工作空间')),
                ('status', models.CharField(default='200', max_length=8, verbose_name='状态')),
                ('ip_address', models.CharField(default='', max_length=64, verbose_name='IP')),
                ('details', models.JSONField(default=dict, verbose_name='详情')),
                ('operate_time', models.DateTimeField(auto_now_add=True, verbose_name='操作时间')),
            ],
            options={
                'db_table': 'operate_log',
                'ordering': ['-operate_time'],
            },
        ),
    ]
