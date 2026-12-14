"""Preview/commit lock ordering and shared large objects on a disposable PostgreSQL 16 cluster.

Windows: .venv\Scripts\python.exe -B scripts/verify_preview_postgres.py
No pre-existing connections, application configuration, migrations or pgvector required.
"""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

from verify_admin_postgres import configure, require, temporary_cluster


def check_lifecycle():
    from django.db import connection, connections, transaction
    from django.utils import timezone
    from knowledge.models import Document, File, FileSourceType, Knowledge, KnowledgeFolder, Paragraph, PublicFileAccess
    from knowledge.preview_files import PREVIEW_TTL, claim_previews, discard_previews, expire_previews, save_preview

    with connection.schema_editor() as editor:
        for model in (KnowledgeFolder, Knowledge, Document, File, Paragraph, PublicFileAccess):
            editor.create_model(model)
    KnowledgeFolder.objects.create(id="default", name="isolated")
    kid = str(Knowledge.objects.create(name="preview", desc="fixture").id)
    owner = dict(workspace_id="default", knowledge_id=kid, user_id=str(uuid4()))

    def upload(payload):
        return save_preview(SimpleNamespace(name="same.pdf", size=len(payload)), payload, [], owner)

    def source(pair):
        return File.objects.get(pk=pair["source_file_id"])

    def remove(pair):
        return discard_previews(**owner, previews=[pair])

    def save_copy(payload):
        row = File(file_name="copy.pdf", source_type=FileSourceType.DOCUMENT, source_id=str(uuid4()))
        row.save(payload)
        return row

    def lo_exists(oid):
        with connection.cursor() as cursor:
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_largeobject_metadata WHERE oid = %s)", [oid])
            return cursor.fetchone()[0]

    def worker(fn, *args):
        try:
            return fn(*args)
        finally:
            connections.close_all()

    original = upload(b"shared")
    linked = save_copy(b"shared")
    require(source(original).loid == linked.loid, "sequential dedup changed")
    require(remove(original) == 1 and linked.get_bytes() == b"shared", "shared blob was removed")
    print("PASS shared blob survives exact discard")

    with ThreadPoolExecutor(max_workers=1) as pool:
        original = upload(b"parallel")
        oid = source(original).loid
        with transaction.atomic():
            File.objects.select_for_update().get(pk=original["source_file_id"])
            copy = pool.submit(worker, save_copy, b"parallel").result(timeout=10)
            require(copy.loid != oid, "locked source reused")
            require(remove(original) == 1, "locked source not removed")
        require(not lo_exists(oid) and copy.get_bytes() == b"parallel", "concurrent copy damaged")
        print("PASS cleanup-first forces independent storage, no orphaned original large object")

        committed = upload(b"committed")
        File.objects.filter(pk=committed["source_file_id"]).update(create_time=timezone.now() - 2 * PREVIEW_TTL)
        with transaction.atomic():
            claim_previews([committed], owner)
            require(pool.submit(worker, expire_previews).result(timeout=10) == 0, "expiry raced import")
            Document.objects.create(knowledge_id=kid, name="kept", char_length=9,
                                    meta={"source_file_id": committed["source_file_id"]})
        require(remove(committed) == 0 and source(committed).get_bytes() == b"committed", "commit not protected")
        print("PASS in-progress claim skips concurrent expiry; committed source remains readable")

        old = upload(b"abandoned")
        old_oid = source(old).loid
        active = upload(b"retry")
        legacy = File(file_name="same.pdf", source_type=FileSourceType.KNOWLEDGE, source_id=kid)
        legacy.save(b"legacy")
        retained = upload(b"already linked")
        Document.objects.create(knowledge_id=kid, name="other", char_length=1,
                                meta={"source_file_id": retained["source_file_id"]})
        File.objects.exclude(pk=active["source_file_id"]).update(create_time=timezone.now() - 2 * PREVIEW_TTL)
        require(expire_previews() == 1 and not lo_exists(old_oid), "wrong expired file selected")
        require(expire_previews() == 0 and source(active).get_bytes() == b"retry", "new source missing")
        require(source(retained).get_bytes() == b"already linked", "referenced source missing")
        require(File.objects.get(pk=legacy.pk).get_bytes() == b"legacy", "legacy source missing")
        require(source(committed).get_bytes() == b"committed", "committed source missing")
        print("PASS only expired pending source removed, legacy/referenced/new/committed preserved")


if __name__ == "__main__":
    with temporary_cluster() as config:
        configure(*config)
        from django.db import connections
        try:
            check_lifecycle()
        finally:
            connections.close_all()
