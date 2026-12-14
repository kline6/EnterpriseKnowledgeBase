"""Native column-major PDF controls. Set KLINE_TEST_GRAIN_PDF for the public NBS fixture."""
import os
import sys
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps"))

from common.handle.impl.text.pdf_text import page_text


class ColumnPage:
    """A text visitor stream with section labels, fragmented decimals and non-table prose."""
    mediabox = SimpleNamespace(width=600)

    def __init__(self):
        self.lines = [
            (40, 720, "Before 2025"), (40, 655, "Alpha"), (40, 640, "Group B"),
            (40, 625, "Beta"), (40, 610, "Gamma"),
            (132, 683, "Cost"), (132, 671, "(USD)"),
            (140, 652, "12.5"), (140, 622, "35.0"), (140, 607, "70.0"),
            (220, 683, "Mass"), (220, 671, "(kg)"),
            (228, 652, "19.6"), (228, 622, "23.1"), (228, 607, "34.8"),
            (60, 705, "Table 7: Delivery"), (40, 580, "After 900"),
        ]

    def extract_text(self, visitor_operand_before, visitor_text):
        for x, y, text in self.lines:
            for part in text.partition("."):
                if part:
                    visitor_text(part, (1, 0, 0, 1, 0, 0), (1, 0, 0, 1, x, y), {}, 9)
                    x += 4 * len(part)
            visitor_text("\n", (1, 0, 0, 1, 0, 0), (1, 0, 0, 1, x, y), {}, 9)
        return self.original()

    def original(self):
        return "".join(line + "\n" for _, _, line in self.lines)


class NativeTableControls(unittest.TestCase):
    def test_column_blocks_become_complete_rows_without_losing_section_or_prose(self):
        page = ColumnPage()
        parsed = page_text(page)
        self.assertEqual(parsed.plain().splitlines(), [
            "Before 2025", "Table 7: Delivery", "Cost(USD) \tMass(kg)",
            "Alpha \t12.5 \t19.6", "Group B", "Beta \t35.0 \t23.1", "Gamma \t70.0 \t34.8", "After 900",
        ])
        self.assertEqual(parsed.plain(top=626, bottom=624), "Beta \t35.0 \t23.1\n")
        self.assertEqual(parsed.table_rows, ("Alpha \t12.5 \t19.6", "Beta \t35.0 \t23.1", "Gamma \t70.0 \t34.8"))
        self.assertEqual(parsed.table_rows[0].replace("\t", ""), "Alpha 12.5 19.6")
        self.assertIs(parsed, page_text(page))

    def test_uncertain_geometry_leaves_the_entire_stream_unchanged(self):
        for issue, position, line in (
            ("duplicate baseline", 13, (228, 652, "23.1")),
            ("wrong label", 3, (40, 632, "Beta")),
            ("extra competing label", 0, (40, 655, "Other possible row")),
            ("distant unrelated label", 3, (-500, 625, "Other column")),
            ("date mistaken for number", 9, (140, 607, "2025.12.01")),
            ("overlapping columns", 12, (141, 652, "19.6")),
            ("wrong unit", 11, (220, 671, "Notes")),
            ("unrelated caption", 15, (60, 570, "Table 8: Other")),
            ("unrelated prose", 15, (60, 705, "Another paragraph")),
            ("missing cell", 8, None),
        ):
            with self.subTest(issue=issue):
                page = ColumnPage()
                if line is None:
                    page.lines.pop(position)
                else:
                    page.lines[position] = line
                self.assertEqual(page_text(page).plain(), page.original())
                self.assertEqual(page_text(page).table_rows, ())

    def test_fragments_painted_in_another_column_are_not_one_number(self):
        page = ColumnPage()
        extract = page.extract_text

        def scattered(visitor_operand_before, visitor_text):
            def render(text, cm, tm, font, size):
                if text == "." and tm[5] == 622:
                    tm = (*tm[:4], 400, tm[5])
                visitor_text(text, cm, tm, font, size)
            return extract(visitor_operand_before, render)

        page.extract_text = scattered
        parsed = page_text(page)
        self.assertEqual(parsed.plain(), page.original())
        self.assertIn("pdf_layout_review", parsed.warnings)

    @unittest.skipUnless(os.environ.get("KLINE_TEST_GRAIN_PDF"), "provide the official NBS 2025 grain PDF")
    def test_official_adjacent_tables_keep_rows_units_and_all_non_whitespace_characters(self):
        # https://www.stats.gov.cn/zs/tjwh/tjkw/tjqk/zgxxb/202512/P020251215313757321618.pdf
        with open(os.environ["KLINE_TEST_GRAIN_PDF"], "rb") as source:
            page = PdfReader(source).pages[0]
            original = page.extract_text()
            parsed = page_text(page)
        text = parsed.plain()
        self.assertEqual(Counter("".join(original.split())), Counter("".join(text.split())))
        self.assertIn("pdf_layout_review", parsed.warnings)
        self.assertEqual(len(parsed.table_rows), 42)
        lines = ["".join(line.split()) for line in text.splitlines()]
        for name, cells in (
            ("全年粮食", "119408.9 71487.6 5986.8"), ("夏粮", "26578.4 14974.6 5634.1"),
            ("早稻", "4742.9 2851.3 6011.9"), ("秋粮", "88087.7 53661.7 6091.8"),
            ("稻谷", "29012.2 20904.1 7205.3"), ("玉米", "44960.8 30123.5 6700.0"),
            ("全国总计", "119408.9 71487.6 5986.8"), ("新疆", "2933.3 2432.3 8291.9"),
        ):
            self.assertEqual(sum(line.endswith(name + cells.replace(" ", "")) for line in lines), 1, name)
        self.assertIn("播种面积(千公顷)总产量(万吨)单位面积产量(公斤/公顷)", lines)
        self.assertLess(text.index("表 1"), text.index("全年粮食"))
        self.assertLess(text.index("表 2"), text.index("全国总计"))


if __name__ == "__main__":
    unittest.main()
