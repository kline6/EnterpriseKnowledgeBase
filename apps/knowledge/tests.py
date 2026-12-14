"""Isolated PostgreSQL document imports; no queue or model calls are made."""
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase

from knowledge.models import Document, File, Knowledge, KnowledgeFolder
from knowledge.preview_files import discard_previews, save_preview
from knowledge.serializers.document import DocumentSerializers


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL large objects")
class DocumentCopyTests(TestCase):
    def setUp(self):
        self.kb = Knowledge.objects.create(
            name="PDF test", desc="copy", folder=KnowledgeFolder.objects.create(id=str(uuid4()), name="test")
        )
        self.owner = dict(workspace_id="default", knowledge_id=str(self.kb.pk), user_id=str(uuid4()))
        self.source = b"same bytes"
        self.refresh = self.enterContext(patch.object(DocumentSerializers.Operate, "refresh"))

    def preview(self):
        return save_preview(SimpleUploadedFile("original.pdf", self.source), self.source, [], self.owner)

    def create(self, pair=None, **flags):
        body = {
            "name": "original.pdf", "paragraphs": [{"content": "Reviewed paragraph"}],
            "source_file_id": (pair or self.preview())["source_file_id"], **flags,
        }
        row, = DocumentSerializers.Batch(data=self.owner).batch_save([body])
        return Document.objects.get(pk=row["id"])

    def replace(self, doc, content):
        return DocumentSerializers.ReplaceSourceFile(data={
            **self.owner, "document_id": str(doc.pk), "file": SimpleUploadedFile("new.pdf", content),
        }).replace()

    @staticmethod
    def stored(doc):
        doc.refresh_from_db()
        return File.objects.get(pk=doc.meta["source_file_id"])

    @staticmethod
    def exists(oid):
        with connection.cursor() as cursor:
            cursor.execute("SELECT EXISTS(SELECT 1 FROM pg_largeobject_metadata WHERE oid=%s)", [oid])
            return cursor.fetchone()[0]

    def test_disabled_copy_does_not_modify_original_or_pending_preview(self):
        original, copy, pending = self.create(), self.create(is_active=False), self.preview()
        self.assertTrue(original.is_active)
        self.assertFalse(copy.is_active)
        self.assertFalse(copy.meta["allow_download"])
        self.assertEqual(self.refresh.call_count, 2)
        oid = self.stored(original).loid
        self.assertEqual(oid, self.stored(copy).loid)
        self.replace(copy, b"replacement")
        self.assertEqual(self.stored(copy).get_bytes(), b"replacement")
        self.assertEqual(self.stored(original).get_bytes(), self.source)
        self.assertEqual(self.stored(original).file_name, "original.pdf")
        self.assertEqual(discard_previews(**self.owner, previews=[pending]), 1)
        self.assertTrue(self.exists(oid))
        self.assertEqual(File.objects.get(source_id=str(original.pk)).get_bytes(), self.source)

    def test_detach_shared_source_and_rollback_after_final_reference_removed(self):
        pair = self.preview()
        first, second = self.create(pair), self.create(pair)
        self.replace(second, b"detached")
        self.assertNotEqual(self.stored(first).id, self.stored(second).id)
        self.assertEqual(self.stored(first).get_bytes(), self.source)
        oid = self.stored(second).loid
        release = File.release_if_unused

        def fail_after_unlink(value):
            release(value)
            self.assertFalse(self.exists(oid))
            raise RuntimeError("forced rollback")

        with patch.object(File, "release_if_unused", side_effect=fail_after_unlink):
            with self.assertRaisesRegex(RuntimeError, "forced rollback"):
                self.replace(second, self.source)
        self.assertTrue(self.exists(oid))
        self.assertEqual(self.stored(second).get_bytes(), b"detached")
        self.replace(second, self.source)
        self.assertFalse(self.exists(oid))
        self.assertEqual(self.stored(first).loid, self.stored(second).loid)
