"""Page-local OCR split regressions using real PDF parsing and deterministic OCR text."""
import io
import unittest
from unittest.mock import patch

from test_pdf_ocr import PdfSplitHandle, ocr, synthetic


def scan(*pages, limit=1024, patterns=(), filtered=False):
    upload = io.BytesIO(synthetic(*(["scan"] * len(pages))))
    upload.name = "scanned.pdf"
    images = []
    with patch.object(ocr._Budget, "read", side_effect=[(text, "") for text in pages]):
        result = PdfSplitHandle().handle(upload, list(patterns), filtered, limit, lambda f: f.getvalue(), images.extend)
    return result, images


class TestOcrContext(unittest.TestCase):
    def test_short_scans_keep_local_fields_and_physical_page_only(self):
        first = "通知\n\n甲字 37 号\n\n这是正文。\n下一行\n\n部门甲\n2031 年 5 月 9 日"
        second = "收件：部门乙\n\n2031 年 5 月 12 日印发"
        result, images = scan(first, second)
        self.assertEqual(result["content"], [
            {"title": "PDF p. 1 (OCR)", "content": first},
            {"title": "PDF p. 2 (OCR)", "content": second},
        ])
        self.assertEqual(result["ocr"]["pages"], [1, 2])
        self.assertEqual(result["ocr"]["skipped_pages"], [])
        self.assertIn("ocr_applied", result["warnings"])
        self.assertEqual(images, [])

    def test_explicit_headings_and_user_patterns_remain_boundaries(self):
        text = "# First\nA\n\nB\n# Second\nC\n\nD"
        result, _ = scan(text)
        self.assertEqual([(r["title"], r["content"].strip()) for r in result["content"]], [
            ("PDF p. 1 (OCR) First", "A\n\nB"), ("PDF p. 1 (OCR) Second", "C\n\nD"),
        ])
        result, _ = scan("A\n\nB", patterns=[r"\n\n+"])
        self.assertEqual([r["content"].strip() for r in result["content"]], ["A", "B"])

    def test_exact_limit_filtering_and_long_pages(self):
        text = "a" * 24 + "\n\n" + "b" * 24
        result, _ = scan(text, limit=50)
        self.assertEqual([row["content"] for row in result["content"]], [text])
        result, _ = scan("A  B\n\nC\tD", filtered=True)
        self.assertEqual([row["content"] for row in result["content"]], ["A B\nCD"])
        result, _ = scan(text * 3, limit=50)
        self.assertTrue(all(0 < len(r["content"]) <= 50 for r in result["content"]))
        self.assertEqual("".join(r["content"] for r in result["content"]).replace("\n", ""), text.replace("\n", "") * 3)


if __name__ == "__main__":
    unittest.main()
