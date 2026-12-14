"""Offline audit of real Kline splitters. No settings file, ORM, model or network.

Default: run Markdown, DOCX, chunk-order and URL checks. Pass --pdf-dir with
the two public originals listed in fixtures/rag-layout/README.md for the PDF
and image-only checks (requires pdftoppm). Derived files are temporary.
"""

import argparse
import hashlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from docx import Document
from docx.oxml import OxmlElement
from docx.shared import Inches, Pt, RGBColor
from PIL import Image
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "scripts" / "fixtures"
ORIGINALS = {
    "NIST-HB44-2026-C.pdf": "41c43b7827bb02725faebe7257bd4032686013975b520ae6671a2ec3cce375db",
    "USGS-FS100-03.pdf": "b762c288249ee1b6f1b026405cb9056c740890a6a6807df0a321091bc29680c0",
}


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def make_word():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Inches(1)
    sec.header.paragraphs[0].text = "KLINE TEST HEADER | NASA Mars mission data"
    sec.footer.paragraphs[0].text = "KLINE TEST FOOTER | Layout sample, not a NASA publication"
    for name, size in (("Normal", 12), ("Heading 1", 17), ("Heading 2", 15), ("Heading 3", 13)):
        style = doc.styles[name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.space_before = Pt(0 if name == "Normal" else 7)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.line_spacing = 1.1
    groups = [
        ("mars-twins.md", "Mars Exploration Rovers", ("Spirit", "Opportunity")),
        ("mars-labs.md", "Mars science missions", ("Curiosity", "Perseverance")),
    ]
    for k, (name, heading, rovers) in enumerate(groups):
        sections = (FIXTURES / "rag-layout" / "documents" / name).read_text("utf8").split("## ")[1:]
        doc.add_heading(heading, level=1).paragraph_format.page_break_before = bool(k)
        for j, section in enumerate(sections):
            if j % 2 == 0:
                doc.add_heading(rovers[j // 2], level=2)
            title, body, source = [s for s in section.strip().splitlines() if s]
            doc.add_heading(title, level=3)
            doc.add_paragraph(body)
            doc.add_paragraph(source)
    doc.add_heading("SI prefixes", level=1).paragraph_format.page_break_before = True
    doc.add_heading("NIST Handbook 44 (2026) / C-3", level=2)
    table = doc.add_table(rows=0, cols=3)
    table.autofit = False
    table.style = "Table Grid"
    for values in [
        ("Prefix", "Symbol", "Power of ten"), ("quetta", "Q", "10^30"),
        ("ronna", "R", "10^27"), ("ronto", "r", "10^-27"), ("quecto", "q", "10^-30"),
    ]:
        for cell, value in zip(table.add_row().cells, values):
            cell.text = value
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    doc.add_paragraph("Source: https://www.nist.gov/system/files/documents/2025/12/30/appc-26-HB44-20251222.pdf#page=3")
    doc.core_properties.title = "Kline parser fixture | Public NASA and NIST facts"
    doc.core_properties.author = doc.core_properties.last_modified_by = "Kline test fixture"
    data = io.BytesIO()
    doc.save(data)
    return data.getvalue()


def pdf_pages(*pages):
    pdf = PdfWriter()
    for page in pages:
        pdf.add_page(page)
    data = io.BytesIO()
    pdf.write(data)
    return data.getvalue()


PREFIXES = (("ronna", "R", "27"), ("ronto", "r", "-27"), ("quetta", "Q", "30"), ("quecto", "q", "-30"))


def check_bipm(source, parse):
    """Independent book and page layout, using the public CGPM resolution."""
    path = source / "BIPM-CGPM27-2022.pdf"
    expected = "380692f41f18a832f08c1d31385b34d12e8cef8d38ba13b6ce1a82f0a5b618ee"
    check(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected, "BIPM edition mismatch")
    original = PdfReader(path)
    check(len(original.pages) == 32, "Unexpected CGPM resolution edition")
    for name, data in ((path.name, path.read_bytes()), ("BIPM-p24.pdf", pdf_pages(original.pages[23]))):
        res, _ = parse(name, data)
        content = "".join(item["content"] for item in res["content"])
        compact = re.sub(r"\s+", "", content)
        for prefix, symbol, exponent in PREFIXES:
            check(f"10^{exponent}{prefix}{symbol}" in compact, f"{name}: wrong sign/symbol for {prefix}")
        if name == "BIPM-p24.pdf":
            check("10^24" in content and "1027" not in content and "1030" not in content,
                  "Plain-text or exponent regression in the English resolution")
            check("pdf_layout_review" in res.get("warnings", []), "Table review not surfaced")


def check_pdfs(source, parse, stress, expect_ocr):
    for name, expected in ORIGINALS.items():
        path = source / name
        check(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected, f"Check original: {name}")
    nist_path, usgs_path = [source / name for name in ORIGINALS]
    nist = PdfReader(nist_path)
    usgs = PdfReader(usgs_path)
    # Older CFF fonts can otherwise dump complete font dictionaries once per text run.
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    from importlib.util import find_spec
    if find_spec("fontTools") is None:
        print("CFF fontTools support unavailable; verify USGS ligatures and hyphenation visually.")
    check(len(nist.pages) == 28 and len(usgs.pages) == 4, "Unexpected reference edition")
    renderer = shutil.which("pdftoppm")
    check(renderer, "pdftoppm is required for a scan of C-3")
    with TemporaryDirectory(prefix="kline-rag-") as tmp:
        output = Path(tmp) / "c3"
        subprocess.run(
            [renderer, "-png", "-f", "3", "-l", "3", "-singlefile", "-scale-to", "1120",
             str(nist_path.resolve()), str(output)], check=True, timeout=40,
        )
        buf = io.BytesIO()
        with Image.open(output.with_suffix(".png")) as png:
            png.convert("RGB").save(buf, format="PDF", resolution=102,
                                    title="Image-only test: NIST Handbook 44 (2026), Appendix C, C-3")
    scan = buf.getvalue()
    scanned_page = PdfReader(io.BytesIO(scan)).pages[0]
    check(not scanned_page.extract_text().strip() and len(scanned_page.images) > 0, "Scan has a text layer")
    result, images = parse("NIST-C3-image-only.pdf", scan)
    if expect_ocr:
        check(not images and result.get("ocr", {}).get("pages") == [1]
              and "ocr_applied" in result.get("warnings", []), "Scan was not recognized locally")
        extracted = str(result["content"]).lower()
        check(sum(word in extracted for word in ("quetta", "ronna", "ronto", "quecto")) >= 2,
              "OCR did not recover the expected public text")
    else:
        check(not images and not result["content"] and "ocr_required" in result.get("warnings", []),
              "An OCR-disabled scan must not become searchable")
    result, images = parse("mixed.pdf", pdf_pages(scanned_page, nist.pages[3]))
    check(not images and "10 millimeters" in str(result["content"]),
          "Mixed native text was lost or a redundant full-page OCR image was saved")
    if expect_ocr:
        check(result.get("ocr", {}).get("pages") == [1], "Wrong OCR page in mixed PDF")
    else:
        check(result.get("ocr", {}).get("skipped_pages") == [1]
              and "ocr_partial" in result.get("warnings", []), "Unprocessed page was not disclosed")
    result, _ = parse("NIST-C3-C4-text.pdf", pdf_pages(nist.pages[2], nist.pages[3]))
    text = " ".join(row["content"] for row in result["content"])
    check("quecto" in text and "10 millimeters" in text and "1 000 kilograms" in text,
          "Same-page notes must not truncate a table")
    for prefix, symbol, exponent in PREFIXES:
        check(re.search(rf"{prefix},\s*\({symbol}\),\s*meaning\s+10\^{exponent}(?!\d)", text),
              f"NIST sign or symbol changed for {prefix}")
    check("mm²" in text and "cm³" in text and "1030" not in text and "1027" not in text, "Unit or power flattened")
    check("pdf_layout_review" in result.get("warnings", []), "NIST layout review not surfaced")
    print("C-3/C-4 diagnostics:", {"flattened_power": "1030" in text, "running_headers": text.count("Handbook 44")})
    result, _ = parse(nist_path.name, nist_path.read_bytes())
    check(any("10 millimeters" in r["content"] for r in result["content"]), "Outline chapter lost")
    for _, _, exponent in PREFIXES:
        check(any("10^" + exponent in r["content"] for r in result["content"]), "Full NIST book lost a power")
    result, images = parse("USGS-FS100-03-page1.pdf", pdf_pages(usgs.pages[0]))
    text = " ".join(r["content"] for r in result["content"])
    check(images > 0 and "Yellowstone" in text and "28.5 inches" in text, "USGS mixed content missing")
    check("pdf_layout_review" in result.get("warnings", []), "USGS column review not surfaced")
    print("Inspect columns separately: retaining text and image references does not certify their order.")
    if stress:
        from common.utils.split_model import smart_split_paragraph

        for name, data in (
            (nist_path.name, nist_path.read_bytes()),
            ("C3-C4-wide.pdf", pdf_pages(nist.pages[2], nist.pages[3])),
            ("USGS-1-wide.pdf", pdf_pages(usgs.pages[0])),
            ("Mars-wide.docx", make_word()),
        ):
            result, _ = parse(name, data, 4096)
            lengths = [len(row["content"]) for row in result["content"]]
            print("wide 4096", name, "max", max(lengths), "above 2000", sum(n > 2000 for n in lengths))
        raw = (FIXTURES / "rag-public/documents/si-prefixes.md").read_text("utf8").split("## ")[-1]
        url = re.search(r"https?://\S+", raw).group()
        for size in (96, 160, 256):
            parts = smart_split_paragraph(raw, size)
            print("context paragraph budget", size, "whole URL", any(url in p for p in parts),
                  "header with target row", any("倍率" in p and "| quecto |" in p for p in parts))


def check_boundaries(split):
    link = "https://science.nasa.gov/mission/mer-spirit/"
    row = "| quecto | q | 10^-30 |"
    for text, atom, size in (
        ("A" * 29 + " end of text.", "", 16),
        ("先读正文再核对资料的来源：" + link, link, 50),
        ("Source: [NASA](" + link + ")", "[NASA](" + link + ")", 55),
        ("SI prefixes\n" + row + "\n", row, 26),
        ("资料按顺序切分。后文也须完整。", "资料按顺序切分。", 9),
        ("NASA Science " + link, "", 7),
    ):
        parts = split(text, size)
        check(all(0 < len(p) <= size for p in parts), "Unexpected size")
        check(re.sub(r"\s", "", "".join(parts)) == re.sub(r"\s", "", text), "Order or content changed")
        check(not atom or any(atom in item for item in parts), f"Broken token: {atom}")
    check(split("   ", 256) == [], "Whitespace-only index block")
    try:
        split("test", 0)
    except ValueError:
        return
    raise AssertionError("An empty budget must fail fast")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path)
    parser.add_argument("--stress", action="store_true", help="add paragraph-limit diagnostics with --pdf-dir")
    parser.add_argument("--bipm", action="store_true", help="also check independent CGPM edition with --pdf-dir")
    parser.add_argument("--expect-ocr", action="store_true", help="exercise local OCR with the supplied PDF fixtures")
    args = parser.parse_args()
    if (args.stress or args.bipm or args.expect_ocr) and not args.pdf_dir:
        parser.error("--stress, --bipm and --expect-ocr require --pdf-dir")
    os.environ["KLINE_PDF_OCR_ENABLED"] = "true" if args.expect_ocr else "false"
    sys.path.insert(0, str(ROOT / "apps"))
    settings.configure(USE_I18N=False)
    # The handlers normally persist images using a database model. Only that
    # container is replaced in this standalone process, never the split functions.
    files = ModuleType("knowledge.models")
    files.File = SimpleNamespace
    with patch.dict(sys.modules, {"knowledge.models": files}):
        from common.chunk import text_to_chunk
        from common.handle.impl.text.doc_split_handle import DocSplitHandle
        from common.handle.impl.text.pdf_split_handle import PdfSplitHandle
        from common.handle.impl.text.text_split_handle import TextSplitHandle

        handlers = {".pdf": PdfSplitHandle(), ".docx": DocSplitHandle(), ".md": TextSplitHandle()}

        def parse(name, data, limit=1000):
            file = io.BytesIO(data)
            file.name = name
            images = []
            res = handlers[Path(name).suffix].handle(file, [], False, limit, lambda f: f.getvalue(), images.extend)
            blocks = [piece for row in res["content"] for piece in text_to_chunk(row["content"])]
            check(all(0 < len(x) <= 256 for x in blocks), f"Chunk length: {name}")
            print(name, "paragraphs", len(res["content"]), "chunks", len(blocks), "short", sum(len(c) < 100 for c in blocks),
                  "images", len(images), "warnings", res.get("warnings", []))
            return res, len(images)

        check_boundaries(text_to_chunk)
        for suite in ("rag-public", "rag-layout"):
            base = FIXTURES / suite
            inputs = {p.name: parse(p.name, p.read_bytes())[0]["content"] for p in (base / "documents").glob("*.md")}
            # The answer keys are read only after parsing and are never index input.
            cases = json.loads((base / "answers.json").read_text("utf8"))
            positives = [c for c in cases if c["kind"] != "negative"]
            check(sum(map(len, inputs.values())) == len(positives), "Heading / paragraph count")
            for case in positives:
                chunks = [text_to_chunk(row["content"]) for row in inputs[case["file"]]]
                hits = sum(all(value in part for value in case["expected"]) for group in chunks for part in group)
                check(hits == 1, f"Ambiguous or fragmented fact: {case['query']}")
            for rows in inputs.values():
                for row in rows:
                    chunks = text_to_chunk(row["content"])
                    for url in re.findall(r"https?://\S+", row["content"]):
                        check(any(url in c for c in chunks), "Source URL split")
        result, _ = parse("NASA-Mars-headings.docx", make_word())
        rows = result["content"]
        check(len(rows) == 9 and not any("KLINE TEST" in str(r) for r in rows), "DOCX header/footer leakage")
        check(all(key in rows[0]["title"] for key in ("Mars Exploration Rovers", "Spirit", "MER-A")),
              "DOCX heading path lost")
        check(any("Prefix" in c and "| quecto | q | 10^-30 |" in c for c in text_to_chunk(rows[-1]["content"])),
              "DOCX table row detached from header")
        if args.pdf_dir:
            check_pdfs(args.pdf_dir, parse, args.stress, args.expect_ocr)
            if args.bipm:
                check_bipm(args.pdf_dir, parse)
        else:
            print("PDF not evaluated (use --pdf-dir).")
    print("Selected parser and boundary assertions passed; no retrieval or model was run.")


if __name__ == "__main__":
    main()
