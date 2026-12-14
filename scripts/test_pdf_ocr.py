"""Offline PDF split tests: real PDFs and parser, deterministic subprocess doubles.

For actual OCR recognition, use the sibling verify_pdf_ocr.py against the local bilingual
engine and public development PDFs. This file never requires a database or a live service.
"""
import io
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps"))
if not settings.configured:
    settings.configure(USE_I18N=False)
with patch.dict(sys.modules, {"knowledge.models": SimpleNamespace(File=SimpleNamespace),
                              "kline.settings": SimpleNamespace(TIME_ZONE="UTC")}):
    from common.handle.impl.text import pdf_ocr as ocr
    from common.handle.impl.text.pdf_split_handle import PdfSplitHandle
    from common.handle.impl.text.zip_split_handle import ZipSplitHandle


def synthetic(*pages):
    writer = PdfWriter()
    for kind in pages:
        page = writer.add_blank_page(612, 792)
        resources = DictionaryObject()
        operations = []
        if kind in ("scan", "footer", "logo", "hybrid", "center"):
            image = DecodedStreamObject()
            size = 192 if kind in ("hybrid", "center") else 8
            image.set_data(bytes(range(64)) * (size * size // 64))
            image.update({
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/ColorSpace"): NameObject("/DeviceGray"),
                NameObject("/Width"): NumberObject(size),
                NameObject("/Height"): NumberObject(size),
                NameObject("/BitsPerComponent"): NumberObject(8),
            })
            resources[NameObject("/XObject")] = DictionaryObject({NameObject("/Img"): writer._add_object(image)})
            transform = "25 0 0 25" if kind == "logo" else "580 0 0 745"
            operations.append(f"q {transform} 15 20 cm /Img Do Q")
        if kind in ("native", "logo", "footer", "hybrid", "center"):
            font = DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })
            resources[NameObject("/Font")] = DictionaryObject({NameObject("/F"): font})
            y = 420 if kind == "center" else 10
            operations.append(f"BT /F 12 Tf 1 0 0 1 15 {y} Tm (Native 702) Tj ET")
        page[NameObject("/Resources")] = resources
        stream = DecodedStreamObject()
        stream.set_data("\n".join(operations).encode())
        page[NameObject("/Contents")] = stream
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def split(upload, handler=None):
    if isinstance(upload, bytes):
        upload = io.BytesIO(upload)
        upload.name = "fixture.pdf"
    images = []
    output = (handler or PdfSplitHandle()).handle(upload, [], False, 1024, lambda f: f.getvalue(), images.extend)
    return output, images


class TestOcr(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"KLINE_PDF_OCR_ENABLED": "true",
                                                  "KLINE_PDF_OCR_LANGUAGES": "eng+chi_sim",
                                                  "KLINE_PDF_OCR_MAX_PAGES": "8"}))
        self.enterContext(patch.object(ocr.shutil, "which", side_effect=lambda name: name))
        self.run = self.enterContext(patch.object(ocr, "_run"))
        self.run.side_effect = self.engine

    @staticmethod
    def engine(args, deadline, data=None):
        if "--list-langs" in args:
            return b"eng\nchi_sim\n"
        if args[0] == "pdftoppm":
            assert Path(args[-1]).name == "input.pdf"
            assert Path(args[-1]).is_file()
            assert args[args.index("-f") + 1] == args[args.index("-l") + 1]
            return b"P5"
        assert data == b"P5"
        return "火 星 车 MER-A 7.73 km".encode()

    def test_native_blank_and_logo_do_not_launch_ocr(self):
        for kind in ("native", "blank", "logo"):
            result, _ = split(synthetic(kind))
            self.assertNotIn("ocr", result)
            if kind != "blank":
                self.assertIn("Native 702", str(result["content"]))
        self.run.assert_not_called()

    def test_footer_overlay_is_not_counted_as_success(self):
        result, images = split(synthetic("footer"))
        self.assertEqual(result["ocr"]["review_pages"], [1])
        self.assertEqual(result["ocr"]["pages"], [])
        self.assertEqual(len(images), 1)
        self.assertIn("ocr_mixed_review", result["warnings"])
        self.assertIn("Native 702", str(result["content"]))
        self.run.assert_not_called()

    def test_mixed_order_without_saved_scan_images(self):
        result, images = split(synthetic("scan", "native", "scan"))
        self.assertEqual(result["ocr"]["pages"], [1, 3])
        self.assertEqual(result["warnings"], ["ocr_applied", "pdf_numeric_review"])
        self.assertEqual([p["content"].strip() for p in result["content"]],
                         ["火星车 MER-A 7.73 km", "Native 702", "火星车 MER-A 7.73 km"])
        self.assertIn("3", result["content"][2]["title"])
        self.assertEqual(images, [])
        self.assertEqual(self.run.call_count, 5)

    def test_disabled_and_missing_tools_do_not_create_files(self):
        with patch.dict(os.environ, {"KLINE_PDF_OCR_ENABLED": "false"}):
            result, images = split(synthetic("scan"))
            self.assertEqual((result["content"], images), ([], []))
            self.assertEqual(result["warnings"], ["ocr_required", "ocr_unavailable"])
        with patch.object(ocr.shutil, "which", return_value=None):
            result, images = split(synthetic("scan", "native"))
            self.assertIn("Native 702", str(result["content"]))
            self.assertEqual(result["warnings"], ["ocr_partial", "ocr_unavailable"])
            self.assertEqual(images, [])
        self.run.assert_not_called()

    def test_fresh_request_resets_budget_and_zip_members_share_it(self):
        data = synthetic("scan")
        archive = io.BytesIO()
        archive.name = "sample.zip"
        with zipfile.ZipFile(archive, "w") as members:
            for name in ("a.pdf", "b.pdf"):
                members.writestr(name, data)
        with patch.dict(os.environ, {"KLINE_PDF_OCR_MAX_PAGES": "2"}):
            with ocr.ocr_batch():
                first, _ = split(data)
                self.assertEqual(first["ocr"]["pages"], [1])
                members, images = split(archive, ZipSplitHandle())
                self.assertEqual(members[0]["ocr"]["pages"], [1])
                self.assertEqual(members[1]["warnings"], ["ocr_limit", "ocr_required"])
                self.assertEqual(images, [])
                final, _ = split(data)
                self.assertEqual(final["content"], [])
            with ocr.ocr_batch():
                fresh, _ = split(data)
                self.assertEqual(fresh["ocr"]["pages"], [1])
        self.assertIsNone(ocr._batch.get())

    def test_partial_success_retains_only_actual_pages(self):
        self.run.side_effect = [b"eng\nosd\n", b"P5", b"Part GX-510", b"P5", b"   \x0c"]
        result, images = split(synthetic("scan", "scan"))
        self.assertEqual(result["ocr"]["language"], "eng")
        self.assertEqual(result["ocr"]["skipped_pages"], [2])
        self.assertEqual(result["ocr"]["pages"], [1])
        self.assertEqual(result["warnings"], ["ocr_applied", "ocr_failed", "ocr_partial", "pdf_numeric_review"])
        self.assertIn("Part GX-510", str(result["content"]))
        self.assertIn("1", self.run.call_args_list[2].args[0])
        self.assertEqual(images, [])

    def test_busy_slot_and_timeout_release_without_partial_files(self):
        data = synthetic("scan")
        with ocr._slot:
            with ThreadPoolExecutor(max_workers=1) as pool:
                result, _ = pool.submit(split, data).result(timeout=3)
            self.assertEqual(result["warnings"], ["ocr_limit", "ocr_required"])
            self.run.assert_not_called()
        self.run.side_effect = subprocess.TimeoutExpired("ocr", 1)
        timed_out, _ = split(data)
        self.assertIn("ocr_limit", timed_out["warnings"])
        self.run.side_effect = self.engine
        recovered, _ = split(data)
        self.assertEqual(recovered["ocr"]["pages"], [1])

    def test_stalled_engine_or_failed_raster_never_invents_text(self):
        for problem in (subprocess.CalledProcessError(1, "ocr"), PermissionError("unavailable")):
            self.run.side_effect = problem
            result, images = split(synthetic("scan"))
            self.assertEqual((result["content"], images), ([], []))
            self.assertIn("ocr_required", result["warnings"])
            self.assertNotIn("ocr_applied", result["warnings"])

    def test_copy_interruption_releases_temp_directory(self):
        def chunks():
            yield b"partial"
            raise OSError("source disconnected")

        upload = SimpleNamespace(chunks=chunks, name="copy.pdf")
        with tempfile.TemporaryDirectory() as root, patch.object(tempfile, "tempdir", root):
            result, _ = split(upload)
            self.assertEqual(result["warnings"], ["pdf_parse_failed"])
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_budget_caps_and_elapsed_deadline(self):
        with patch.dict(os.environ, {"KLINE_PDF_OCR_MAX_PAGES": "200", "KLINE_PDF_OCR_TIMEOUT_SECONDS": "999"}):
            budget = ocr._Budget()
        self.assertEqual((budget.remaining, budget.seconds), (20, 60))
        budget.deadline = 0
        self.assertEqual(budget.read("unused.pdf", 1), ("", "ocr_limit"))
        self.run.assert_not_called()


    @staticmethod
    def tsv_line(text, line=1, score=92):
        return f"5\t1\t1\t1\t{line}\t1\t23\t44\t68\t29\t{score}\t{text}\n"

    def test_hybrid_crop_uses_visible_band_and_preserves_exact_native_footer(self):
        tsv = self.tsv_line("Native     702") + self.tsv_line("New plate 702A", 2)
        self.run.side_effect = [b"eng\nchi_sim\n", b"P5", tsv.encode()]
        result, images = split(synthetic("hybrid"))
        render = self.run.call_args_list[1].args[0]
        self.assertLess(int(render[render.index("-H") + 1]), 2400)
        self.assertIn("tsv", self.run.call_args_list[2].args[0])
        self.assertEqual(result["ocr"]["pages"], [1])
        self.assertEqual(result["ocr"]["hybrid_pages"], [1])
        self.assertEqual([row["title"] for row in result["content"]], ["PDF p. 1 (OCR)", "PDF p. 1 (native)"])
        self.assertEqual([row["content"].strip() for row in result["content"]], ["New plate 702A", "Native 702"])
        self.assertEqual(images, [])

    def test_low_quality_and_duplicate_only_remain_reviewable(self):
        for tsv in (self.tsv_line("Native 702"), self.tsv_line("uncertain", score=31), "no rows"):
            self.run.side_effect = [b"eng\n", b"P5", tsv.encode()]
            result, images = split(synthetic("hybrid"))
            self.assertEqual(result["ocr"]["hybrid_pages"], [])
            self.assertEqual(result["ocr"]["review_pages"], [1])
            self.assertEqual(result["ocr"]["pages"], [])
            self.assertEqual(len(images), 1)
            self.assertIn("Native 702", str(result["content"]))
            self.assertNotIn("uncertain", str(result["content"]))

    def test_central_native_text_is_not_a_header_or_footer(self):
        result, images = split(synthetic("center"))
        self.assertEqual(result["ocr"]["review_pages"], [1])
        self.assertEqual(len(images), 1)
        self.run.assert_not_called()

    def test_numeric_warning_preserves_literals(self):
        value = "Baselines 1030, 1027; 0.075 and -6.25. Printed 107’ and 10°"
        self.run.side_effect = [b"eng\n", b"P5", value.encode()]
        result, _ = split(synthetic("scan"))
        self.assertEqual(result["content"][0]["content"].strip(), value)
        self.assertEqual(result["ocr"]["numeric_review_pages"], [1])
        self.assertIn("pdf_numeric_review", result["warnings"])
        self.assertTrue(ocr._numeric_review("10°", SimpleNamespace(dpi=300)))
        self.assertFalse(ocr._numeric_review("Section 1030", SimpleNamespace(dpi=300)))

    def test_review_only_after_all_pages_and_only_once_per_batch(self):
        text = "申报北海清风学校中心\r\n核对北海清凤学校中心\r\n未确认北海清凤。"
        original = b"P5\n256 256\n255\n" + bytes(range(256)) * 256
        first = "<span class='ocrx_word'>北海清风学校中心</span>"
        short = ("<span class='ocrx_word'>未确认北海清</span>"
                 "<span class='ocrx_word'>凤<span><span>凤</span><span>风</span></span></span>")
        rows = (first, first, short)
        probe = "<html>" + "".join(f"<span class='ocr_line'>{r}</span>" for r in rows) + "</html>"
        self.run.side_effect = [b"chi_sim\n", original, text.encode(), original, "其余信息".encode(),
                                probe.encode(), original, text.encode()]
        with ocr.ocr_batch():
            result, _ = split(synthetic("scan", "scan"))
            again, _ = split(synthetic("scan"))
        self.assertEqual(result["ocr"]["pages"], [1, 2])
        self.assertEqual(result["content"][0]["content"], text.replace("\r\n", "\n"))
        self.assertEqual(result["content"][1]["content"], "其余信息")
        self.assertEqual(result["ocr"]["name_checks"], [
            {"page": 1, "source": "北海清凤学校中心", "candidate": "北海清风学校中心", "offset": 13},
            {"page": 1, "source": "北海清凤", "candidate": "北海清风", "offset": 25},
        ])
        self.assertEqual(self.run.call_args_list[2].args[2], original)
        self.assertIn("lstm_choice_mode=2", self.run.call_args_list[5].args[0])
        self.assertNotEqual(self.run.call_args_list[5].args[2], original)
        self.assertNotIn("name_checks", again["ocr"])
        self.assertEqual(self.run.call_count, 8)

    def test_name_review_requires_unambiguous_context_and_independent_evidence(self):
        a, b = "北海清风学校中心", "北海清凤学校中心"
        for wrong in [a + b, a + "\n" + a, a + "\n" + b + "\n北海清峰",
                      a + "\n" + b + "\n" + b, a + "\n" + b + "。" * 4096]:
            self.assertIsNone(ocr._name_pair(wrong))
        text = a + "\n" + b + "\n未确认北海清凤。"
        pair = ocr._name_pair(text)
        self.assertIsNotNone(pair)

        def review(*values):
            data = "".join(f"<p class='ocr_line'><span class='ocrx_word'>{v}</span></p>" for v in values)
            return ocr._name_checks(text, pair, 4, f"<html>{data}</html>".encode())

        self.assertEqual(review(a, b), [])
        self.assertEqual(review(a), [])
        self.assertEqual(review(a, a, "未确认北海清凤。"),
                         [{"page": 4, "offset": 9, "source": b, "candidate": a}])
        self.assertEqual(review(b, b), [{"page": 4, "offset": 0, "source": a, "candidate": b}])

    def test_optional_probe_failure_does_not_discard_authoritative_ocr(self):
        original = b"P5\n256 256\n255\n" + bytes(range(256)) * 256
        text = "北海清风学校中心\n北海清凤学校中心"
        for invalid in (b"malformed", b"x" * 1048577, subprocess.TimeoutExpired("ocr", 0.1), OSError()):
            self.run.side_effect = [b"chi_sim\n", original, text.encode(), invalid]
            result, _ = split(synthetic("scan"))
            self.assertEqual(result["content"][0]["content"], text)
            self.assertEqual(result["ocr"]["pages"], [1])
            self.assertNotIn("name_checks", result["ocr"])
            self.assertNotIn("ocr_limit", result["warnings"])

    def test_profile_is_request_local_and_resets(self):
        from threading import Barrier
        barrier = Barrier(2)
        self.run.side_effect = lambda *args: b"eng\nchi_sim\nchi_tra\nosd\n"

        def check(profile):
            with ocr.ocr_batch(profile):
                barrier.wait(timeout=5)
                budget = ocr._batch.get()
                budget._prepare(9999999999)
                chosen = budget.language
            return chosen, ocr._batch.get()

        with ThreadPoolExecutor(max_workers=2) as workers:
            choices = list(workers.map(check, ("zh-Hans", "zh-Hant")))
        self.assertEqual(choices, [("eng+chi_sim", None), ("eng+chi_tra", None)])
        self.assertIsNone(ocr._batch.get())

    def test_explicit_profile_does_not_substitute_another_language(self):
        with ocr.ocr_batch("zh-Hant"):
            result, _ = split(synthetic("scan"))
        self.assertEqual(result["content"], [])
        self.assertEqual(result["ocr"]["language"], "")
        self.assertIn("ocr_unavailable", result["warnings"])
        with ocr.ocr_batch("en"):
            result, _ = split(synthetic("scan"))
        self.assertEqual(result["ocr"]["language"], "eng")
        with self.assertRaises(KeyError), ocr.ocr_batch("not-an-option"):
            self.fail("unknown profile should never be entered")


if __name__ == "__main__":
    unittest.main(verbosity=2)
