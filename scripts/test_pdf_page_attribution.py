"""Offline PDF page-attribution regressions. Add --grain-pdf PATH for the pinned public issue."""
import argparse
import hashlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

# Reuse the standalone split harness and scan fixture, not the recognition engine.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_pdf_ocr import PdfSplitHandle, ocr, synthetic
from common.handle.impl.text.pdf_text import page_text
from common.utils.split_model import filter_special_char

GRAIN_SHA256 = "fe884755c9c63c944cc4ef8d826f5f1fd9cd0222002474592bc3207885a18dba"
grain_pdf = None


def native_pdf(*pages, outline=(), links=()):
    writer = PdfWriter()
    for lines in pages:
        page = writer.add_blank_page(612, 792)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F"): font})
        })
        stream = DecodedStreamObject()
        stream.set_data("\n".join(
            f"BT /F 12 Tf 1 0 0 1 50 {700 - 30*i} Tm ({line}) Tj ET"
            for i, line in enumerate(lines)
        ).encode("ascii"))
        page[NameObject("/Contents")] = stream
    for title, page in outline:
        writer.add_outline_item(title, page)
    for source, target in links:
        writer.add_annotation(source, Link(rect=(0, 0, 1, 1), target_page_index=target))
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def split(data, limit=1024, patterns=None, with_filter=False):
    upload = io.BytesIO(data)
    upload.name = "sample.pdf"
    return PdfSplitHandle().handle(upload, patterns or [], with_filter, limit, lambda f: f.getvalue(), lambda images: None)


class PageAttribution(unittest.TestCase):
    def test_public_newspaper_has_one_physical_page(self):
        if grain_pdf is None:
            self.skipTest("Supply the public statistics issue with --grain-pdf")
        data = grain_pdf.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), GRAIN_SHA256)
        result = split(data, limit=512)
        rows = result["content"]
        self.assertGreater(len(rows), 1)
        self.assertIn("7950", "".join(p["title"] + p["content"] for p in rows))
        self.assertNotIn("ocr", result)
        for row in rows:
            self.assertTrue(row["title"].startswith("PDF p. 1 (native)"), row["title"])
            self.assertLessEqual(len(row["title"]), 255)

    def test_recognized_rows_stay_whole_with_and_without_filtering(self):
        if grain_pdf is None:
            self.skipTest("Supply the public statistics issue with --grain-pdf")
        data = grain_pdf.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), GRAIN_SHA256)
        recognized = page_text(PdfReader(io.BytesIO(data)).pages[0]).table_rows
        self.assertEqual(len(recognized), 42)
        for limit in (512, 1024):
            for filtered in (False, True):
                with self.subTest(limit=limit, filtered=filtered):
                    rows = split(data, limit=limit, with_filter=filtered)["content"]
                    self.assertTrue(rows)
                    self.assertTrue(all(len(r["content"]) <= limit for r in rows))
                    self.assertTrue(all(r["title"].startswith("PDF p. 1 (native)") for r in rows))
                    for line in recognized:
                        expected = filter_special_char(line) if filtered else line
                        self.assertEqual(sum(r["content"].count(expected) for r in rows), 1, expected)

    def test_printed_numbers_are_text_not_page_labels_and_blank_pages_count(self):
        result = split(native_pdf(["Printed page 8", "First body"], [], ["Printed page 9", "Last body"]))
        self.assertEqual([p["title"] for p in result["content"]], ["PDF p. 1 (native)", "PDF p. 3 (native)"])
        self.assertEqual([p["content"].splitlines() for p in result["content"]],
                         [["Printed page 8", "First body"], ["Printed page 9", "Last body"]])

    def test_custom_heading_survives_each_subdivision_without_crossing_pages(self):
        data = native_pdf(["Heading A", "X" * 120], ["Heading B", "Y" * 80])
        rows = split(data, limit=50, patterns=[r"(?m)^Heading.*"])["content"]
        self.assertEqual([r["title"] for r in rows], ["PDF p. 1 (native) Heading A"] * 3
                         + ["PDF p. 2 (native) Heading B"] * 2)
        self.assertEqual("".join(r["content"].strip() for r in rows), "X" * 120 + "Y" * 80)

    def test_bookmarked_chapter_spanning_pages(self):
        data = native_pdf(["One", "Start"], ["Middle"], ["Two", "End"], outline=[("One", 0), ("Two", 2)])
        rows = split(data)["content"]
        self.assertEqual([(r["title"], r["content"].strip()) for r in rows], [
            ("PDF p. 1 (native) One", "Start"), ("PDF p. 2 (native) One", "Middle"),
            ("PDF p. 3 (native) Two", "End"),
        ])

    def test_linked_chapters_and_preface_keep_their_own_physical_pages(self):
        data = native_pdf(["Intro A"], ["Intro B"], ["Contents"], ["One", "Start"], ["Middle"], ["Two", "End"],
                          links=[(2, 3), (2, 5)])
        rows = split(data)["content"]
        self.assertEqual([(r["title"], r["content"].strip()) for r in rows], [
            ("PDF p. 1 (native)", "Intro A"), ("PDF p. 2 (native)", "Intro B"),
            ("PDF p. 4 (native) One", "Start"), ("PDF p. 5 (native) One", "Middle"),
            ("PDF p. 6 (native) Two", "End"),
        ])

    def test_native_neighbors_of_ocr_pages_keep_absolute_indices(self):
        with patch.object(ocr._Budget, "read", side_effect=[("Scan A", ""), ("Scan B", "")]):
            result = split(synthetic("scan", "native", "blank", "scan"))
        self.assertEqual(result["ocr"]["pages"], [1, 4])
        self.assertEqual([(r["title"], r["content"].strip()) for r in result["content"]], [
            ("PDF p. 1 (OCR)", "Scan A"), ("PDF p. 2 (native)", "Native 702"), ("PDF p. 4 (OCR)", "Scan B"),
        ])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--grain-pdf", type=Path)
    args, rest = parser.parse_known_args()
    grain_pdf = args.grain_pdf
    unittest.main(argv=[sys.argv[0], *rest])
