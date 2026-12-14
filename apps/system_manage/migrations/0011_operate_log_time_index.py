"""Build the log paging index outside a transaction, without blocking ordinary PostgreSQL writes."""
from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ('system_manage', '0010_workspace_member_integrity'),
    ]

    operations = [
        AddIndexConcurrently(
            model_name='operatelog',
            index=models.Index(fields=['-operate_time', '-id'], name='operate_log_time_id_idx'),
        ),
    ]
