"""Offline checks for the OCR preparation path. No network, images or real packages."""

import io
import subprocess
import sys
import tarfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_local_ocr as ocr  # noqa: E402


def archive(files):
    result = io.BytesIO()
    with tarfile.open(mode="w", fileobj=result) as tar:
        for name, data in files:
            ocr.qa.add(tar, name, data)
    return result.getvalue()


class OcrPackagingTests(unittest.TestCase):
    def test_default_is_offline(self):
        with patch.object(sys, "argv", ["prepare_local_ocr.py"]), patch("subprocess.run") as run:
            ocr.main()
            run.assert_not_called()

    def test_fetch_uses_signed_exact_versions_and_no_host_mounts(self):
        _, script, pins = ocr.inputs()
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, b"packages")) as run:
            self.assertEqual(ocr.fetch(pins), b"packages")
        cmd = run.call_args.args[0]
        self.assertIn(ocr.qa.BASE_ID, cmd)
        self.assertIn("--pull=never", cmd)
        self.assertIn("--rm", cmd)
        self.assertFalse(set(cmd) & {"-v", "--volume", "--mount", "--privileged", "-e", "--env"})
        self.assertIn("signed-by=/usr/share/keyrings/debian-archive-keyring.gpg", ocr.FETCH)
        self.assertIn("Dir::Etc::sourceparts=-", ocr.FETCH)
        self.assertIn("Acquire::https::AllowRedirect=false", ocr.FETCH)
        specs = cmd[-len(pins):]
        self.assertEqual(len(set(specs)), 59)
        for package in ("poppler-utils", "tesseract-ocr", "tesseract-ocr-eng", "tesseract-ocr-chi-sim",
                        "tesseract-ocr-chi-tra", "tesseract-ocr-osd", "gcc-14-base"):
            version, = [spec for spec in specs if spec.startswith(package + "=")]
            self.assertIn(version.encode(), script)
        self.assertIn("tesseract-ocr-eng=1:4.1.0-2", specs)

    def test_independent_sha_and_filename_checks(self):
        name = "example_1_amd64.deb"
        pins = {name: ocr.qa.digest(b"example")}
        for files in ([], [(name, b"other")], [(name, b"example")] * 2, [("../" + name, b"example")]):
            with self.subTest(files=files), self.assertRaises(RuntimeError):
                ocr.context_bytes(archive(files), "local", b"lock", b"installer", pins)
        blob = ocr.context_bytes(archive([(name, b"example")]), "local", b"lock", b"installer", pins)
        with tarfile.open(mode="r:", fileobj=io.BytesIO(blob)) as tar:
            self.assertEqual(set(tar.getnames()), {"Dockerfile", "packages/" + name,
                                                  "packages/trixie-amd64.sha256", "packages/install.sh"})
            self.assertIn(b"--offline", tar.extractfile("Dockerfile").read())

    def test_required_api_and_retrieval_paths_are_in_reviewed_overlay(self):
        required = {
            "common/handle/impl/text/pdf_ocr.py", "common/handle/impl/text/pdf_split_handle.py",
            "knowledge/api/document.py", "knowledge/serializers/document.py", "knowledge/views/document.py",
            "application/chat_pipeline/compound_evidence.py", "knowledge/vector/compound_retrieval.py",
        }
        self.assertEqual(required.difference(ocr.qa.PATCHES), set())
        self.assertEqual(len(ocr.qa.PATCHES), len(set(ocr.qa.PATCHES)))

    def test_cached_ui_cannot_claim_new_frontend_fingerprint(self):
        with patch.object(ocr.qa, "check_base"), patch.object(ocr.qa, "check_ocr", return_value="local"), \
                patch.object(ocr.qa, "docker") as docker:
            with self.assertRaisesRegex(RuntimeError, "backend-only"):
                ocr.qa.build_image(None, "current", runtime="local")
            docker.assert_not_called()

    def test_ocr_parent_requires_locked_inputs_and_exact_layers(self):
        tag = "kline-ocrqa-000000000000:local"
        valid = f"{tag.split(':')[0]} {ocr.LOCK_SHA} {ocr.SCRIPT_SHA}"
        for result in (["wrong"], [valid, '["base"]', '["other", "extra"]'],
                       [valid, '["base"]', '["base", "extra", "extra"]']):
            with self.subTest(result=result), patch.object(ocr.qa, "docker", side_effect=result):
                with self.assertRaises(RuntimeError):
                    ocr.qa.check_ocr(tag)
        replies = [valid, '["base"]', '["base", "extra"]', "expected"]
        with patch.object(ocr.qa, "docker", side_effect=replies):
            self.assertEqual(ocr.qa.check_ocr(tag), "expected")

    def test_signed_stage_and_notices(self):
        dockerfile = (ocr.qa.ROOT / "installer/Dockerfile").read_text(encoding="utf-8")
        base = (ocr.qa.ROOT / "installer/Dockerfile-base").read_text(encoding="utf-8")
        final = dockerfile.rsplit("\nFROM ", 1)[-1]
        self.assertIn("source=installer/ocr", final)
        self.assertIn("kline-ocr-install.sh --signed", final)
        self.assertNotIn("/usr/share/doc/*", base)
        self.assertNotIn("/usr/share/doc/*", final)
        _, script, _ = ocr.inputs()
        self.assertIn(b'sha256sum --check --strict --quiet trixie-amd64.sha256', script)
        self.assertIn(b'"/usr/share/doc/$pkg/copyright"', script)
        self.assertIn(b"/usr/share/common-licenses/GPL-2", script)


if __name__ == "__main__":
    unittest.main()
