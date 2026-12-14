"""Blind public-data scan exercise. No user files, provider or network by default.

These are synthetic *scans*, not NASA documents. Only dates and destinations
from https://science.nasa.gov/mission/galileo/ and
https://science.nasa.gov/mission/cassini/ are used, in freshly composed text.
See fixtures/rag-holdout/README.md for the scoring and limitations.
"""
import argparse
import hashlib
import io
import re
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, IndirectObject, NameObject

from verify_public_rag import LOCAL_MODEL, Run, check, emit, uuid

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FONT = Path("C:/Windows/Fonts/NotoSansSC-VF.ttf")
TEXT = {
    "en": (
        "Synthetic scan | Cassini",
        "The mission target was Saturn.",
        "Launch date: 1997-10-15",
        "Grand finale: 2017-09-15",
        "Source: NASA Science",
    ),
    "sc": (
        "合成扫描件：伽利略号",
        "探测目标：木星。",
        "发射日期：1989年10月18日。",
        "进入木星轨道：1995年12月7日。",
        "资料来源：美国国家航空航天局。",
    ),
    "tc": (
        "合成掃描件：卡西尼號",
        "探測目標：土星。",
        "發射日期：1997年10月15日。",
        "任務結束：2017年9月15日。",
        "資料來源：美國國家航空航天局。",
    ),
    "blank": (),
}
# Reference anchors are never written to PDF text or its metadata.
FACTS = {
    "en": ("Cassini", "Saturn", "1997-10-15", "2017-09-15"),
    "sc": ("伽利略号", "木星", "1989年10月18日", "1995年12月7日"),
    "tc": ("卡西尼號", "土星", "1997年10月15日", "2017年9月15日"),
}
NATIVE = "Galileo mission end: 2003-09-21"
CAPTION = "Synthetic page | printed folio"
# Bare sideways pixels and pages explicitly corrected by /Rotate are different.
CASES = {
    "english": ["en"],
    "simplified": ["sc"],
    "traditional": ["tc"],
    "interleaved": ["sc", "native", "en"],
    "partial": ["en", "blank"],
    "blank": ["blank"],
    "native-control": ["native"],
    "page-rotation": ["corrected"],
    "sideways": ["sideways"],
    "folio": ["captioned"],
}
BITMAP = {"corrected": "en", "sideways": "en", "captioned": "sc"}


def add_text(page, text):
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
    op = DecodedStreamObject()
    # Streams must be indirect PDF objects. A direct /Contents stream can
    # appear readable to pypdf but prevent Poppler rendering subsequent pages.
    prior = page.get_contents()
    body = prior.get_data() + b"\n" if prior is not None else b""
    op.set_data(body + f"BT /F1 14 Tf 1 0 0 1 38 404 Tm ({text}) Tj ET".encode("ascii"))
    page.replace_contents(op)


def fixtures(font):
    check(font.is_file(), "Supply --font pointing at a CJK font; do not substitute boxes")
    emit("FONT_SHA256", hashlib.sha256(font.read_bytes()).hexdigest())
    face = ImageFont.truetype(str(font), 57)
    # Use the font's regular (rather than default hairline) weight if variable.
    if font.name == "NotoSansSC-VF.ttf":
        face.set_variation_by_axes([400])
    cache = {}
    for tag, lines in TEXT.items():
        im = Image.new("RGB", (1650, 1200), "white")
        draw = ImageDraw.Draw(im)
        for i, line in enumerate(lines):
            check(draw.textlength(line, font=face) <= 1410, "Reference scan clipped")
            draw.text((115, 212 + i * 159), line, font=face, fill="black")
        cache[tag] = im
    for name, tags in CASES.items():
        doc = PdfWriter()
        for tag in tags:
            if tag == "native":
                add_text(doc.add_blank_page(594, 432), NATIVE)
                continue
            image = cache[BITMAP.get(tag, tag)]
            if tag in ("corrected", "sideways"):
                image = image.transpose(Image.Transpose.ROTATE_90)
            buf = io.BytesIO()
            image.save(buf, format="PDF", quality=93, resolution=200)
            page = doc.add_page(PdfReader(buf).pages[0])
            if tag == "corrected":
                page.rotate(90)
            if tag == "captioned":
                add_text(page, CAPTION)
        data = io.BytesIO()
        doc.write(data)
        pages = PdfReader(data).pages
        for tag, page in zip(tags, pages, strict=True):
            expected = NATIVE if tag == "native" else CAPTION if tag == "captioned" else ""
            check(isinstance(page.raw_get("/Contents"), IndirectObject), "Invalid direct content stream")
            check(page.extract_text().strip() == expected, "Unexpected searchable layer")
            check(len(page.images) == (0 if tag == "native" else 1), "Unexpected image count")
        yield name + ".pdf", data.getvalue(), tags


def compact(text):
    return re.sub(r"\s+", "", text).casefold()


def grade(result, tags):
    raw = "\n".join(item["content"] for item in result["content"])
    text = compact(re.sub(r"!\[[^\]]*\]\([^)]*\)", "", raw))
    info = result.get("ocr") or {}
    seen = info.get("pages", [])
    missed = info.get("skipped_pages", [])
    warnings = result.get("warnings", [])
    anchors, wanted, blanks, positions = [], [], [], []
    for n, tag in enumerate(tags, 1):
        if tag == "native":
            anchors.append(NATIVE)
            positions.append(text.find(compact(NATIVE)))
        elif tag == "blank":
            blanks.append(n)
        else:
            wanted.append(n)
            if tag == "captioned":
                anchors.append(CAPTION)
            facts = FACTS[BITMAP.get(tag, tag)]
            anchors.extend(facts)
            positions.append(text.find(compact(facts[0])))
    missing = [key for key in anchors if compact(key) not in text]
    native_ok = all(text.count(compact(key)) == 1 for key in anchors if key in (NATIVE, CAPTION))
    blank_ok = not blanks or (not set(seen).intersection(blanks) and
                              (not text and not result["content"] if not anchors else
                               all(n in missed for n in blanks)))
    facts_ok = not missing and native_ok and blank_ok and positions == sorted(positions)
    provenance = seen == wanted and (not wanted or "ocr_applied" in warnings)
    titles = [item.get("title", "") for item in result["content"]]
    titles_match = all(any(t.startswith(f"PDF p. {n} (OCR)") for t in titles) for n in seen)
    return dict(ok=facts_ok and provenance, recovered=len(anchors) - len(missing),
                expected=len(anchors), missing=missing, ordered=positions == sorted(positions),
                pages=seen, skipped=missed, warnings=warnings, native_intact=native_ok,
                blank_safe=blank_ok, chars=len(text), review=info.get("review_pages", []),
                language=info.get("language"), titles_match=titles_match)


def measure(files, parse):
    counts = {}
    for name, data, tags in files:
        res = parse(name, data)
        row = grade(res, tags)
        counts[name] = row
        emit("SCAN", {"file": name, "sha256": hashlib.sha256(data).hexdigest(), **row})
    emit("SUMMARY", {"files": len(counts), "passed": sum(x["ok"] for x in counts.values()),
                     "found": sum(x["recovered"] for x in counts.values()),
                     "expected": sum(x["expected"] for x in counts.values())})
    return all(row["ok"] for row in counts.values())


def offline(files):
    sys.path.insert(0, str(ROOT / "apps"))
    from django.conf import settings
    settings.configure(USE_I18N=False)
    model = ModuleType("knowledge.models")
    model.File = SimpleNamespace
    with patch.dict(sys.modules, {"knowledge.models": model}):
        from common.handle.impl.text.pdf_split_handle import PdfSplitHandle
        def parse(name, data):
            f = io.BytesIO(data)
            f.name = name
            return PdfSplitHandle().handle(f, [], False, 4096, lambda s: s.getvalue(), lambda _: None)
        return measure(files, parse)


def live(files, args):
    from verify_unseen_rag import login, own_kb
    run = Run(args)
    try:
        login(run)
        kid = own_kb(run, "scan")
        prefix = run.path(kid, "document")
        def parse(name, data):
            row, = run.api("POST", prefix + "/split", files=[("file", (name, data, "application/pdf"))],
                           data={"limit": "4096", "with_filter": "false"})
            check(row["name"] == name, "Unexpected preview")
            if row["content"]:
                pair = {k: uuid(row[k]) for k in ("source_file_id", "preview_id")}
                count = run.api("POST", prefix + "/discard_preview", json={"previews": [pair]})["discarded"]
                check(count == 1, "Preview cleanup failed")
            else:
                check(not row.get("preview_id") and not row.get("source_file_id"), "Unsearchable preview leaked")
            return row
        ok = measure(files, parse)
        check(run.api("GET", prefix + "/1/30")["total"] == 0, "Preview created documents")
        return ok
    finally:
        run.session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=DEFAULT_FONT)
    parser.add_argument("--container")
    parser.add_argument("--id")
    parser.add_argument("--port", type=int)
    parser.set_defaults(model=LOCAL_MODEL)
    args = parser.parse_args()
    suite = fixtures(args.font)
    if any((args.container, args.id, args.port)):
        check(all((args.container, args.id, args.port)), "Pin the exact QA container, ID and assigned loopback port")
        passed = live(suite, args)
    else:
        passed = offline(suite)
    sys.exit(0 if passed else 1)
