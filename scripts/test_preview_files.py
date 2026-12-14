"""Offline preview lifecycle contract. No project settings, credentials, services or migrations."""
import ast
import hashlib
import importlib.util
import io
import secrets
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import List
from unittest.mock import patch
from uuid import uuid4

import django
from django.conf import settings

if settings.configured:
    raise RuntimeError("Run as a standalone process only.")
settings.configure(SECRET_KEY=secrets.token_hex(32), USE_I18N=False, USE_TZ=True,
                   DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}})
django.setup()

from django.db import connection, models, transaction
from django.utils import timezone

ROOT = Path(__file__).resolve().parents[1] / "apps" / "knowledge"


class Row(models.Model):
    id = models.UUIDField(default=uuid4, primary_key=True)

    class Meta:
        abstract = True
        app_label = "preview_contract"


class File(Row):
    source_type = models.TextField(default="KNOWLEDGE")
    source_id = models.TextField()
    file_name = models.TextField(default="")
    file_size = models.IntegerField(default=0)
    sha256_hash = models.TextField()
    meta = models.JSONField(default=dict)
    create_time = models.DateTimeField(default=timezone.now)

    def save(self, data):
        self.sha256_hash = hashlib.sha256(data).hexdigest()
        super().save()


class Knowledge(Row):
    workspace_id = models.TextField()


class Document(Row):
    meta = models.JSONField(default=dict)


class PublicFileAccess(Row):
    source_type = models.TextField()
    source_id = models.TextField()


class Paragraph(Row):
    knowledge_id = models.UUIDField()
    content = models.TextField()


tables = (Knowledge, File, Document, PublicFileAccess, Paragraph)
with connection.schema_editor() as editor:
    for table in tables:
        editor.create_model(table)
spec = importlib.util.spec_from_file_location("preview_files", ROOT / "preview_files.py")
module = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {
    "knowledge.models": SimpleNamespace(**{t.__name__: t for t in tables},
                                       FileSourceType=SimpleNamespace(KNOWLEDGE="KNOWLEDGE")),
    "common.exception.app_exception": SimpleNamespace(AppUnauthorizedFailed=PermissionError),
}):
    spec.loader.exec_module(module)


class PreviewTests(unittest.TestCase):
    def setUp(self):
        for table in tables:
            table.objects.all().delete()
        self.kid = str(Knowledge.objects.create(workspace_id="default").pk)
        self.uid = str(uuid4())
        self.ctx = dict(workspace_id="default", knowledge_id=self.kid, user_id=self.uid)

    def preview(self, *images):
        upload = SimpleNamespace(name="same.pdf", size=3)
        return module.save_preview(upload, b"abc", images, self.ctx)

    def discard(self, *pairs):
        return module.discard_previews("default", self.kid, self.uid, pairs)

    def test_duplicate_name_exact_ownership_and_idempotence(self):
        a, b = self.preview(), self.preview()
        self.assertEqual(module.discard_previews("default", self.kid, str(uuid4()), [a]), 0)
        self.assertEqual(module.discard_previews("other", self.kid, self.uid, [a]), 0)
        self.assertEqual(module.discard_previews("default", str(uuid4()), self.uid, [a]), 0)
        self.assertEqual(self.discard({**a, "preview_id": b["preview_id"]}), 0)
        self.assertEqual(self.discard(a, a), 1)
        self.assertEqual(self.discard(a), 0)
        self.assertTrue(File.objects.filter(pk=b["source_file_id"]).exists())

    def test_rollback_then_retry_same_source(self):
        a = self.preview()
        with self.assertRaises(RuntimeError), transaction.atomic():
            module.claim_previews([a], self.ctx)
            raise RuntimeError("simulate failed submit")
        with self.assertRaises(PermissionError), transaction.atomic():
            module.claim_previews([a], {**self.ctx, "user_id": str(uuid4())})
        with transaction.atomic():
            module.claim_previews([a, a], self.ctx)
        self.assertEqual(self.discard(a), 0)
        self.assertEqual(File.objects.get().meta, {})

    def test_cancel_before_submit(self):
        a = self.preview()
        self.assertEqual(self.discard(a), 1)
        with self.assertRaises(PermissionError), transaction.atomic():
            module.claim_previews([a], self.ctx)

    def test_rendered_inventory_does_not_adopt_existing(self):
        existing = File(source_id=self.kid)
        existing.save(b"legacy")
        new = File(meta={"content": b"rendered"})
        a = self.preview(existing, new, new)
        self.assertEqual(File.objects.count(), 3)
        self.assertEqual(self.discard(a), 1)
        self.assertEqual(File.objects.get().pk, existing.pk)

    def test_expiry_preserves_new_committed_legacy_linked_and_public(self):
        pending, saved, linked, public = [self.preview() for _ in range(4)]
        legacy = File(source_id=self.kid)
        legacy.save(b"abc")
        Document.objects.create(meta={"source_file_id": linked["source_file_id"]})
        PublicFileAccess.objects.create(source_type="FILE", source_id=public["source_file_id"])
        with transaction.atomic():
            module.claim_previews([saved], self.ctx)
        from datetime import timedelta

        now = timezone.now()
        File.objects.update(create_time=now - module.PREVIEW_TTL)
        self.preview()
        # The job uses a strict age cutoff. Never depend on successive Windows clock ticks.
        with patch.object(timezone, "now", return_value=now):
            self.assertEqual(module.expire_previews(), 0)
        with patch.object(timezone, "now", return_value=now + timedelta(seconds=1)):
            self.assertEqual(module.expire_previews(), 1)
            self.assertEqual(module.expire_previews(), 0)
        self.assertEqual(File.objects.count(), 5)
        self.assertFalse(File.objects.filter(pk=pending["source_file_id"]).exists())
        self.assertTrue(File.objects.filter(pk=legacy.pk).exists())

    def test_referenced_image_preserved(self):
        image = File(meta={"content": b"page"})
        pair = self.preview(image)
        Paragraph.objects.create(knowledge_id=self.kid, content=f"![pic](./oss/file/{image.pk})")
        self.assertEqual(self.discard(pair), 0)
        self.assertEqual(File.objects.count(), 2)

    def test_rotating_window_and_unknown_signature(self):
        from datetime import datetime, timezone as tz

        abandoned = [self.preview() for _ in range(26)]
        File.objects.update(create_time=timezone.now() - 2 * module.PREVIEW_TTL)
        File.objects.filter(pk=abandoned[0]["source_file_id"]).update(meta={module.MARKER: "obsolete"})
        epoch = int(timezone.now().timestamp()) // 3600 * 3600
        with patch.object(module.timezone, "now", return_value=datetime.fromtimestamp(epoch, tz.utc)):
            first = module.expire_previews()
        with patch.object(module.timezone, "now", return_value=datetime.fromtimestamp(epoch + 1800, tz.utc)):
            second = module.expire_previews()
        self.assertLessEqual(first, 25)
        self.assertEqual(first + second, 25)
        self.assertEqual(str(File.objects.get().pk), abandoned[0]["source_file_id"])

    def test_requests_are_bounded(self):
        pair = self.preview()
        for rows, expected in (([], False), ([pair], True), ([pair] * 101, False)):
            self.assertEqual(module.DiscardRequest(data={"previews": rows}).is_valid(), expected)

    def test_split_empty_scan_and_multi_document_archive(self):
        code = ast.parse((ROOT / "serializers/document.py").read_text(encoding="utf8"))
        split = next(n for n in ast.walk(code) if isinstance(n, ast.ClassDef) and n.name == "Split")
        parse = next(n for n in split.body if getattr(n, "name", "") == "file_to_paragraph")
        buffer = next(n for n in code.body if getattr(n, "name", "") == "FileBufferHandle")
        results = [{"name": "scan.pdf", "content": [], "warnings": ["ocr_required"]}]

        def handle(file, patterns, flag, limit, get_buffer, save):
            save([File(meta={"content": b"page"})])
            return results

        handler = SimpleNamespace(support=lambda *args: True, handle=handle)
        ns = dict(List=List, split_handles=[handler], default_split_handle=handler, save_preview=module.save_preview)
        exec(compile(ast.Module(body=[buffer, parse], type_ignores=[]), "<split>", "exec"), ns)
        upload = io.BytesIO(b"abc")
        upload.size, upload.name = 3, "scan.pdf"
        run = lambda: ns["file_to_paragraph"](SimpleNamespace(data=self.ctx), upload, [], False, 4096)
        self.assertEqual(run()[0]["warnings"], ["ocr_required"])
        self.assertNotIn("preview_id", results[0])
        self.assertEqual(File.objects.count(), 0)
        results[:] = [dict(name=name, content=[{"content": name}]) for name in ("a", "b")]
        a, b = run()
        self.assertEqual(a["preview_id"], b["preview_id"])
        self.assertEqual(a["source_file_id"], b["source_file_id"])
        self.assertEqual(self.discard(a, b), 1)
        self.assertEqual(File.objects.count(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
