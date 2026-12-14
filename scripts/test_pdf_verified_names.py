"""Opt-in real, offline name review checks through the PDF upload splitter.

Run with pdftoppm, Tesseract 5.5.3 (eng+chi_sim) and KLINE_TEST_OCR_NAMES=1.
Set KLINE_TEST_SHISHI_PDF to the original two-page public PDF. The independent
controls rasterize text in memory with local Windows fonts; no PDFs are saved.
"""
import hashlib
import io
import os
import re
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
from test_pdf_ocr import split

FONTS = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"
CONTROL_FONTS = all((FONTS / f).is_file() for f in ("simsun.ttc", "simhei.ttf"))
SHISHI_SHA256 = "0d6764074fa63abb81b0d7b2c7bed00e18fe7aac249d2d77110dc610bec7de94"


def control(title, *names):
    image = Image.new("RGB", (1700, 2400), "white")
    draw = ImageDraw.Draw(image)
    heading = ImageFont.truetype(str(FONTS / "simhei.ttf"), 65)
    body = ImageFont.truetype(str(FONTS / "simsun.ttc"), 52)
    draw.text((180, 515), f"关于{title}水务服务中心年度工作报告", font=heading, fill="black")
    draw.text((180, 670), "本次核对使用以下项目资料，请逐项复核。", font=body, fill="black")
    for index, name in enumerate(names):
        line = f"项目单位：{name}水务服务中心，编号：{2310 + index}。"
        draw.text((180, 805 + 120 * index), line, font=body, fill="black")
    draw.text((180, 1370), "上述资料核对后归档，请保留原始记录。", font=body, fill="black")
    draw.text((180, 1490), "复核日期：2026 年 2 月 27 日", font=body, fill="black")
    out = io.BytesIO()
    image.save(out, format="PDF", resolution=210, quality=90)
    return out.getvalue()


@unittest.skipUnless(os.getenv("KLINE_TEST_OCR_NAMES") == "1", "requires local Chinese OCR")
class TestVerifiedNames(unittest.TestCase):
    def recognize(self, data, pages):
        self.assertFalse(any(p.extract_text().strip() for p in PdfReader(io.BytesIO(data)).pages))
        result, images = split(data)
        self.assertEqual(images, [])
        self.assertIn("ocr_applied", result["warnings"])
        self.assertEqual(result["ocr"]["pages"], pages)
        self.assertEqual(result["ocr"]["skipped_pages"], [])
        rows = [r["content"] for r in result["content"] if r["title"] == "PDF p. 1 (OCR)"]
        self.assertEqual(len(rows), 1)
        return rows[0], result["ocr"].get("name_checks", [])

    @unittest.skipUnless(os.getenv("KLINE_TEST_SHISHI_PDF"), "supply original Shishi PDF")
    def test_public_scan_offers_both_offsets_without_rewriting_original(self):
        data = Path(os.environ["KLINE_TEST_SHISHI_PDF"]).read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), SHISHI_SHA256)
        text, checks = self.recognize(data, [1, 2])
        self.assertIn("2026年2月27日", "".join(text.split()))
        self.assertIn("石狮祥芝库西海洋公司", text)
        offsets = [m.start() for m in re.finditer("石狮祥艺", text)]
        self.assertEqual(len(offsets), 2)
        self.assertEqual(sorted(c["offset"] for c in checks), offsets)
        for check in checks:
            self.assertEqual(check["page"], 1)
            self.assertTrue(text.startswith(check["source"], check["offset"]))
            self.assertTrue(check["source"].startswith("石狮祥艺"))
            self.assertEqual(check["candidate"], "石狮祥芝" + check["source"][4:])
            self.assertIn(check["candidate"], text)

    @unittest.skipUnless(CONTROL_FONTS, "Windows fonts")
    def test_repeated_and_distinct_names_are_not_reconciled_by_majority(self):
        for names in (("清河青山", "清河青山", "清河青山"),
                      ("清河青山", "清河青川"),
                      ("清河青山", "清河青山", "清河青川", "清河青川"),
                      ("石狮祥艺", "石狮祥芝", "石狮祥艺", "石狮祥艺")):
            with self.subTest(names=names):
                text, checks = self.recognize(control(*names), [1])
                self.assertEqual(re.findall(r"([\u4e00-\u9fff]{4})水务服务中心", text), list(names))
                self.assertFalse(checks)

    @unittest.skipUnless(CONTROL_FONTS, "Windows fonts")
    def test_wrong_ocr_must_not_be_overruled_by_a_different_real_name(self):
        text, checks = self.recognize(control("临溪高桥", "临溪高桥", "临溪扁桥", "临溪扁桥"), [1])
        self.assertEqual(text.count("临溪高桥"), 2)
        # The reference engine reads 扁 as 局. Neither reading can justify a change to 高.
        self.assertEqual(len(re.findall(r"临溪[扁局]桥", text)), 2)
        self.assertFalse(checks)


if __name__ == "__main__":
    unittest.main(verbosity=2)
