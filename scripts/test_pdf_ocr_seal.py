"""Offline checks for PDF seal handling. No OCR engine or database required."""
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps"))
from common.handle.impl.text import pdf_ocr as ocr


class TestSeal(unittest.TestCase):
    def setUp(self):
        self.rgb = np.full((800, 600, 3), 255, dtype=np.uint8)
        self.red = (242, 72, 80)
        self.rgb[32:56, 70:530] = self.red  # A red heading is not a stamp.
        y, x = np.ogrid[:800, :600]
        r2 = (x - 170) ** 2 + (y - 204) ** 2
        self.ring = (r2 >= 61 ** 2) & (r2 <= 68 ** 2)
        self.rgb[self.ring] = self.red
        self.header = b"P5\n600 800\n255\n"
        self.args = ["pdftoppm", "-singlefile", "-scale-to", "2400", "-f", "1", "-l", "1", "scan.pdf"]

    def render(self, problem=None, remaining=8):
        gray = self.header + self.rgb.mean(axis=2).astype("uint8").tobytes()
        color = b"P6" + self.header[2:] + self.rgb.tobytes()
        with patch.object(ocr, "_run", return_value=color, side_effect=problem) as run:
            deadline = time.monotonic() + remaining
            result = ocr._suppress_red_seal(gray, self.args, deadline)
            if remaining < 1:
                run.assert_not_called()
            else:
                self.assertEqual(run.call_args.args[0], self.args)
                self.assertLessEqual(run.call_args.args[1], deadline)
        return gray, result

    def test_only_the_seal_is_lightened_and_dark_ink_survives(self):
        self.rgb[196:206, 120:223] = 32
        gray, actual = self.render()
        self.assertEqual(actual[:len(self.header)], self.header)
        before, after = [np.frombuffer(buf, "uint8", offset=len(self.header)).reshape(800, 600)
                         for buf in (gray, actual)]
        self.assertGreater(after[self.ring].mean(), 220)
        self.assertTrue(np.all(after[196:206, 120:223] == 32))
        np.testing.assert_array_equal(before[~self.ring], after[~self.ring])

    def test_red_logo_without_overlapping_dark_ink_keeps_original(self):
        before, after = self.render()
        self.assertEqual(before, after)

    def test_rectangular_box_with_text_is_not_a_round_seal(self):
        self.rgb[self.ring] = 255
        self.rgb[140:268, 106:234] = self.red
        self.rgb[148:260, 114:226] = 255
        self.rgb[196:206, 120:223] = 32
        before, after = self.render()
        self.assertEqual(before, after)

    def test_optional_color_pass_may_not_discard_grayscale(self):
        for problem in (subprocess.TimeoutExpired("pdftoppm", 1), OSError(), [b"P6\n1 1\n255\nabc"]):
            before, after = self.render(problem)
            self.assertEqual(before, after)
        before, after = self.render(remaining=0.5)
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main(verbosity=2)
