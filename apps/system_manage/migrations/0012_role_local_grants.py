"""Legacy role settings are descriptive only. No role or membership is promoted."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('system_manage', '0011_operate_log_time_index')]

    operations = [
        migrations.AddField(
            model_name='role',
            name='local_grants',
            field=models.JSONField(null=True, editable=False, verbose_name='本地目录只读授权'),
        ),
    ]
