from django.db import migrations, models
from django.db.models.functions import Cast


def check_legacy_links(apps, schema_editor):
    """Do not retire old links until their exact replacement is present.

    A previous release may already have run system_manage.0005, or new legacy
    links may have appeared between migrations. Keep both tables stable until
    the existing cleanup statement completes, in this same atomic migration.
    """
    connection = schema_editor.connection
    if connection.vendor == 'postgresql':
        schema_editor.execute("SET LOCAL lock_timeout = '5s'")
        schema_editor.execute('LOCK TABLE application_knowledge_mapping IN SHARE ROW EXCLUSIVE MODE')
        schema_editor.execute('LOCK TABLE resource_mapping IN SHARE MODE')
    links = apps.get_model('application', 'ApplicationKnowledgeMapping').objects.using(connection.alias)
    mappings = apps.get_model('system_manage', 'ResourceMapping').objects.using(connection.alias)
    duplicates = links.values('application_id', 'knowledge_id').annotate(n=models.Count('pk')).filter(n__gt=1)
    replacements = mappings.filter(
        source_type='APPLICATION', target_type='KNOWLEDGE',
        source_id=Cast(models.OuterRef('application_id'), models.CharField()),
        target_id=Cast(models.OuterRef('knowledge_id'), models.CharField()),
    )
    if duplicates.exists() or links.filter(~models.Exists(replacements)).exists():
        raise RuntimeError(
            'Duplicate or unmapped legacy knowledge links. No links were removed. Back up the database, '
            'review application_knowledge_mapping against resource_mapping and retry.'
        )


class Migration(migrations.Migration):

    dependencies = [
        ('application', '0008_chat_ip_address_chat_source_chatrecord_ip_address_and_more'),
        ('system_manage', '0005_resourcemapping'),
    ]

    operations = [
        migrations.RunPython(check_legacy_links, migrations.RunPython.noop),
        migrations.RunSQL(
            "DELETE FROM application_knowledge_mapping;",
            reverse_sql=migrations.RunSQL.noop
        ),
    ]
