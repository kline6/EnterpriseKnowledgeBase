from django.db import migrations

from ._collation import refresh_collation


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ('system_manage', '0005_resourcemapping'),
    ]

    operations = [
        migrations.RunPython(refresh_collation, reverse_code=migrations.RunPython.noop, atomic=False),
    ]
