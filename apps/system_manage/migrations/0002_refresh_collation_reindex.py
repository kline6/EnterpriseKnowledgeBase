from django.db import migrations

from ._collation import refresh_collation


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("system_manage", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(refresh_collation, atomic=False)
    ]
