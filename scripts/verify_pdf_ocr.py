"""Local Tesseract verification; no network/database. Requires offline development PDFs.

Usage: python -B scripts/verify_pdf_ocr.py [--directory tmp/kline-rag-ocr-dev]
The four bilingual/blank/mixed development fixtures are not customer data. Optional
--nist points at the rasterized C-3 public page. Never compare OCR'd exponents to the PDF.
"""
import argparse
import io
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps"))
if not settings.configured:
    settings.configure(USE_I18N=False)
with patch.dict(sys.modules, {"knowledge.models": SimpleNamespace(File=SimpleNamespace)}):
    from common.handle.impl.text.pdf_split_handle import PdfSplitHandle


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def parse(source, rotation=0):
    raw = source.read_bytes()
    if rotation:
        doc = PdfWriter()
        for page in PdfReader(io.BytesIO(raw)).pages:
            doc.add_page(page).rotate(rotation)
        rotated = io.BytesIO()
        doc.write(rotated)
        raw = rotated.getvalue()
    upload = io.BytesIO(raw)
    upload.name = source.name
    images = []
    started = time.monotonic()
    result = PdfSplitHandle().handle(upload, [], False, 1024, lambda f: f.getvalue(), images.extend)
    rows = result["content"]
    stats = result.get("ocr") or {}
    flags = set(result.get("warnings") or [])
    text = "\n".join(row["content"] for row in rows)
    check(not images, "scan stored as attachment")
    check("ocr" in result and stats.get("language"), "local engine/languages unavailable")
    print(source.name, rotation, round(time.monotonic() - started, 3), "s", stats, sorted(flags))
    return text, stats, flags


def run(directory, nist=None):
    for angle in (0, 90, 180, 270):
        text, stats, flags = parse(directory / "bilingual-dev.pdf", angle)
        check(stats["pages"] == [1, 2] and not stats["skipped_pages"], "incomplete bilingual scan")
        check("ocr_applied" in flags, "OCR missing review notice")
        check(all(item in text for item in ("火星车", "MER-A", "7.73", "Meridiani Planum", "2018-06-10")),
              f"bilingual facts lost at rotation {angle}")
    text, stats, flags = parse(directory / "mixed-dev.pdf")
    check(stats["pages"] == [1] and "10 millimeters" in text and "Meridiani Planum" in text,
          "native or OCR text lost in mixed document")
    text, stats, flags = parse(directory / "partial-dev.pdf")
    check(stats["pages"] == [1] and stats["skipped_pages"] == [2]
          and "ocr_partial" in flags and "2018-06-10" in text, "partial result was not disclosed")
    text, stats, flags = parse(directory / "empty-dev.pdf")
    check(not text and not stats["pages"] and stats["skipped_pages"] == [1]
          and {"ocr_required", "ocr_failed"} <= flags, "blank scan misreported")
    if nist:
        text, stats, flags = parse(nist)
        check(stats["pages"] == [1] and all(word in text for word in ("quetta", "ronna", "ronto", "quecto")),
              "NIST heading anchors missing")
        print("NIST prefix names only. Validate digits, layout, and exponents against the original.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "tmp" / "kline-rag-ocr-dev")
    parser.add_argument("--nist", type=Path)
    options = parser.parse_args()
    run(options.directory, options.nist)
