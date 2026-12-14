"""Local raster orientation controls; no external models or services."""
import io
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from pypdf import PdfReader, PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps"))
from common.handle.impl.text import pdf_ocr as ocr


def tsv(*scores):
    return "\n".join(
        f"5\t1\t1\t1\t1\t1\t20\t{y}\t100\t12\t{score}\t{label}" for y, score, label in scores
    )


def pgm(array):
    return f"P5\n{array.shape[1]} {array.shape[0]}\n255\n".encode() + array.tobytes()


class TestScanOrientation(unittest.TestCase):
    def setUp(self):
        self.line = np.full((500, 740), 255, np.uint8)
        for x in range(40, 650, 20):
            self.line[180:205, x:x + 7] = 12
        self.line[180:185, 55:75] = 0

    def test_weak_ambiguous_or_short_probe_does_not_change_orientation(self):
        for weak, strong in [(18, 62), (82, 90), (95, 96), (35, "nan"), (5, 110)]:
            self.assertEqual(ocr._direction(tsv((2, weak, "AAAAA9999"), (63, strong, "BBBBB9999")), 50), 0)
        self.assertEqual(ocr._direction(tsv((3, 95, "KA-1")), 50), 0)
        self.assertEqual(ocr._direction(tsv((3, 91, "A19 1234 567")), 50), 1)
        self.assertEqual(ocr._direction(tsv((70, 91, "A19 1234 567")), 50), -1)

    def test_only_confident_sample_may_rotate_and_never_injects_probe_text(self):
        for turns, correction in [(0, 0), (1, -1), (2, -1), (3, 0)]:
            src = pgm(np.rot90(self.line, turns))
            high = 7 if correction == 0 else 102
            sample = tsv((high, 95, "REVERSEONLY")).encode()
            with patch.object(ocr, "_run", return_value=sample) as run:
                angle, out = ocr._orient_scan(src, "engine", "eng", time.monotonic() + 8)
                self.assertEqual(angle, -turns % 4)
                self.assertEqual(out, pgm(self.line))
                self.assertEqual(run.call_count, 1)
                self.assertNotIn(b"REVERSEONLY", out)

    def test_repaint_is_limited_to_one_copy_and_leaves_original_orientation_intact(self):
        writer = PdfWriter()
        writer.add_blank_page(480, 640).rotate(180)
        writer.add_blank_page(600, 800)
        stream = io.BytesIO()
        writer.write(stream)
        src = PdfReader(stream).pages[0]
        old = stream.getvalue()
        # A tiny simulated renderer output avoids an extra color pass.
        gray = pgm(np.ones((32, 48), np.uint8))
        with patch.object(ocr, "_run", return_value=gray) as render:
            def run():
                return ocr._repaint_color_scan(__file__, src, 2, "poppler", time.monotonic() + 8)

            self.assertEqual(run(), (gray, False))
            copy = PdfReader(io.BytesIO(render.call_args.args[2]))
            self.assertEqual(len(copy.pages), 1)
            self.assertEqual(copy.pages[0].rotation, 0)
            self.assertEqual(src.rotation, 180)
            self.assertEqual(stream.getvalue(), old)
            with patch.object(ocr.os.path, "getsize", return_value=4 * 1024 * 1024 + 1):
                self.assertIsNone(run())
            render.assert_called_once()
            render.side_effect = subprocess.TimeoutExpired("poppler", 1)
            self.assertIsNone(run())

    def test_deadlines_blank_scans_and_failed_probes_preserve_input(self):
        src = pgm(self.line)
        with patch.object(ocr, "_run") as run:
            for data in (pgm(np.full_like(self.line, 255)), b"P5", src[:-20]):
                self.assertIs(ocr._orient_scan(data, "engine", "eng", time.monotonic() + 7)[1], data)
            self.assertIs(ocr._orient_scan(src, "engine", "eng", time.monotonic() + 1)[1], src)
            run.assert_not_called()
            run.side_effect = subprocess.TimeoutExpired("engine", 0.1)
            self.assertIs(ocr._orient_scan(src, "engine", "eng", time.monotonic() + 7)[1], src)
            run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
