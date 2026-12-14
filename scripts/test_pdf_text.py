"""Native pypdf layout controls; no network, database or customer documents."""
import io
import sys
import unittest
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps"))

from common.handle.impl.text.pdf_text import page_text


def render(operations):
    """A small synthetic typesetting control, never part of the search corpus."""
    pdf = PdfWriter()
    page = pdf.add_blank_page(612, 792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F"): font}),
    })
    stream = DecodedStreamObject()
    stream.set_data(("BT " + operations + " ET").encode("ascii"))
    page[NameObject("/Contents")] = stream
    buf = io.BytesIO()
    pdf.write(buf)
    buf.seek(0)
    return page_text(PdfReader(buf).pages[0])


class PdfTextControls(unittest.TestCase):
    def test_ordinary_four_digit_numbers_and_heading(self):
        result = render("/F 16 Tf 1 0 0 1 48 710 Tm (Section 1030) Tj "
                        "/F 11 Tf 1 0 0 1 48 690 Tm (1027 2022 10-30) Tj")
        self.assertIn("Section 1030", result.plain())
        self.assertIn("1027 2022 10-30", result.plain())
        self.assertNotIn("^", result.plain())
        self.assertNotIn("Section", result.plain(top=700))
        self.assertFalse(result.warnings)

    def test_smaller_same_baseline_is_not_superscript(self):
        result = render("/F 10 Tf 1 0 0 1 48 710 Tm (10) Tj "
                        "/F 7 Tf 1 0 0 1 59 710 Tm (30) Tj")
        self.assertEqual("".join(result.plain().split()), "1030")

    def test_different_base_with_separate_negative_sign(self):
        result = render("/F 10 Tf 1 0 0 1 48 710 Tm (7) Tj "
                        "/F 7 Tf 1 0 0 1 54 713 Tm (-) Tj 1 0 0 1 57 713 Tm (12) Tj")
        self.assertEqual(result.plain().strip(), "7^-12")

    def test_rescaled_text_matrix_inside_one_font(self):
        result = render("/F 1 Tf 10 0 0 10 48 710 Tm (8) Tj "
                        "7 0 0 7 54 713 Tm (15) Tj 10 0 0 10 63 710 Tm ( cells) Tj")
        self.assertIn("8^15", result.plain())

    def test_year_with_raised_note_is_not_merged_or_inferred_power(self):
        result = render("/F 10 Tf 1 0 0 1 48 710 Tm (2022) Tj "
                        "/F 7 Tf 1 0 0 1 70 713 Tm (1) Tj")
        self.assertIn("2022¹", result.plain())
        self.assertIn("pdf_numeric_review", result.warnings)

    def test_distant_column_not_joined(self):
        result = render("/F 10 Tf 1 0 0 1 48 710 Tm (10) Tj "
                        "/F 7 Tf 1 0 0 1 310 713 Tm (30) Tj")
        self.assertNotIn("^", result.plain())
        self.assertNotIn("1030", result.plain())

    def test_explicit_rise_without_reliable_geometry_warns(self):
        result = render("/F 10 Tf 1 0 0 1 48 710 Tm (5) Tj 3 Ts (12) Tj 0 Ts")
        self.assertIn("pdf_numeric_review", result.warnings)


if __name__ == "__main__":
    unittest.main()
