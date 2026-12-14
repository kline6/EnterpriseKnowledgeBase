"""Offline, synthetic/public-only OCR diagnostics in a fixed local read-only image.

Requires an assigned resource window and an already verified local image.
Does not call the product, edit any model, or substitute digits for exponents.
"""
import argparse
import hashlib
import io
import re
import subprocess
from xml.etree import ElementTree

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

from verify_unseen_scans import DEFAULT_FONT, FACTS, ROOT, compact, fixtures
from verify_public_rag import check, emit

IMAGE = "sha256:134dd4276c7d62a830424754696dd6e45856e6e4bf63b5d8a3d244223b1ca390"
LANG = ("eng+chi_sim", "eng+chi_tra", "eng+chi_sim+chi_tra")
SOURCES = {
    "NIST-C3-image-only.pdf": "fff62f75b2521c24b0143f7311cdc4e57f1a86362f357bf268efce00a2939b48",
    "BIPM-p24.pdf": "93f79362ec360ac7cabdab8a5b83e5b9744fbc56be05d8e39c473db2ebf97a51",
}
POWERS = [("quetta", "30"), ("ronna", "27"), ("ronto", "-27"), ("quecto", "-30")]
PLAIN = ("1030", "1027", "2026", "10-30", "0.0037", "-17.2")


def raster(data, language):
    check(language in LANG, "Unrecognized language arm")
    cmd = ["docker", "--context", "desktop-linux", "run", "--rm", "-i", "--network=none", "--read-only",
           "--pull=never", "--memory=256m", "--cpus=1", "--pids-limit=32",
           "--tmpfs=/var/lib/postgresql/data:size=4m", "--tmpfs=/tmp:size=32m", "--env=OMP_THREAD_LIMIT=1",
           f"--env=KLINE_PDF_OCR_LANGUAGES={language}", "--entrypoint=/bin/bash", IMAGE, "-o", "pipefail", "-c",
           'pdftoppm -singlefile -gray -scale-to 2400 -f 1 -l 1 - | '
           'tesseract stdin stdout -l "$KLINE_PDF_OCR_LANGUAGES" --dpi 250 --psm 1 -c hocr_char_boxes=1 hocr']
    result = subprocess.run(cmd, capture_output=True, input=data, timeout=35)
    if result.returncode:
        raise RuntimeError(f"OCR process {result.returncode}: {result.stderr.decode('utf-8', 'replace')[-250:]}")
    check(result.stdout.startswith(b"<?xml"), "No hOCR returned")
    lines = []
    for line in ElementTree.fromstring(result.stdout).iter():
        if line.get("class") not in {"ocr_line", "ocr_header", "ocr_caption", "ocr_textfloat"}:
            continue
        words = []
        for word in line.iter():
            if word.get("class") != "ocrx_word":
                continue
            conf = re.search(r"x_wconf (\d+)", word.get("title", ""))
            boxes = []
            for item in word.iter():
                if item.get("class") != "ocrx_cinfo" or not item.text:
                    continue
                box = re.search(r"x_bboxes (\d+) (\d+) (\d+) (\d+)", item.get("title", ""))
                certainty = re.search(r"x_conf ([\d.]+)", item.get("title", ""))
                if box:
                    boxes.append([item.text, *map(int, box.groups()), float(certainty[1]) if certainty else None])
            chars = "".join(c[0] for c in boxes) if boxes else "".join(word.itertext()).strip()
            if chars:
                words.append((chars, int(conf[1]) if conf else None, boxes))
        if words:
            lines.append(words)
    return lines


def pdf_image(page):
    out = io.BytesIO()
    page.save(out, format="PDF", quality=96, resolution=200)
    data = out.getvalue()
    check(not PdfReader(io.BytesIO(data)).pages[0].extract_text().strip(), "Unintended text layer")
    return data


def numeric(short_edge):
    # True raised glyphs and same-baseline controls. Neither is recoverable by inspecting a digit sequence.
    page = Image.new("RGB", (1800, 1440), "white")
    pen = ImageDraw.Draw(page)
    reg = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 58)
    sup = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 37)
    pen.text((105, 125), "Synthetic scan | SI prefixes and numeric controls", font=reg, anchor="ls", fill="black")
    for i, (term, power) in enumerate(POWERS):
        y = 265 + i * 126
        label = f"{term}   factor   10"
        pen.text((105, y), label, font=reg, anchor="ls", fill="black")
        pen.text((106 + pen.textlength(label, font=reg), y - 27), power, font=sup, anchor="ls", fill="black")
    for i, first in enumerate(range(0, len(PLAIN), 2)):
        text = "Control values:  " + "   and   ".join(PLAIN[first:first+2])
        pen.text((105, 855 + i * 121), text, font=reg, anchor="ls", fill="black")
    pen.text((105, 1300), "Literal caret controls:  10^30  and  10^-27", font=reg, anchor="ls", fill="black")
    if short_edge < 1440:
        page = page.resize((int(short_edge * 1.25), short_edge), Image.Resampling.LANCZOS)
    return pdf_image(page)


def language_probes():
    needed = {"simplified.pdf": "sc", "traditional.pdf": "tc", "english.pdf": "en"}
    for name, data, _ in fixtures(DEFAULT_FONT):
        if name not in needed:
            continue
        for setting in LANG:
            lines = raster(data, setting)
            whole = compact("".join(word for line in lines for word, _, _ in line))
            anchors = FACTS[needed[name]]
            emit("LANG", dict(file=name, language=setting, recovered=sum(compact(s) in whole for s in anchors),
                              missing=[s for s in anchors if compact(s) not in whole], title=whole[:28]))
        if name == "traditional.pdf":
            break


def text(line):
    return " ".join(w[0] for w in line)


def check_numbers(name, data):
    lines = raster(data, LANG[0])
    synthetic = name.startswith("synthetic")
    selected = [line for line in lines if synthetic or
                any(k in text(line).lower() for k, _ in POWERS)]
    raw = " ".join(text(line) for line in selected)
    # Preserve signs and spelling. Only an actual marker (caret or superscript)
    # earns a hit; also report how often all literal factor glyphs survive.
    present, intact = [], []
    for term, power in POWERS:
        for line in selected:
            literal = compact(text(line))
            if term not in literal:
                continue
            raised = power.translate(str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻"))
            if "10^" + power in literal or "10" + raised in literal:
                present.append(term)
            if "10" + power in literal or term in present:
                intact.append(term)
            break
    emit("NUMBER", dict(name=name, sha256=hashlib.sha256(data).hexdigest(),
                        literal_marker=present, factor_glyphs_without_inferring=intact,
                        baseline_values=[s for s in PLAIN if re.search(r"(?<![\d.])" + re.escape(s) + r"(?![\d.])",
                                         " ".join(text(x) for x in selected if 'control' in text(x).lower()))]
                        if synthetic else None, line_count=len(selected), chars=len(raw)))
    for line in selected:
        if synthetic or any(key in text(line).lower() for key, _ in POWERS):
            # Report geometry and confidence only for numeric portions of the public data.
            values = [(word, conf, [[char, y2-y1, y2, round(c, 1) if c is not None else None]
                                     for char, _, y1, _, y2, c in boxes])
                      for word, conf, boxes in line if any(s.isdigit() for s in word) and len(word) <= 10]
            emit("GLYPH", dict(file=name, literal=text(line)[:100] if synthetic else
                               [term for term, _ in POWERS if term in text(line).lower()], values=values))


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-isolated", action="store_true")
    parser.add_argument("--part", choices=("language", "numbers", "all"), default="all")
    parser.add_argument("--published", action="store_true", help="include pinned NIST scan and rendered CGPM page")
    args = parser.parse_args()
    if not args.run_isolated:
        print("No run requested. Requires a dedicated local resource window; no downloads.")
        return
    if args.part in ("all", "language"):
        language_probes()
    if args.part in ("all", "numbers"):
        for size in (1440, 288):
            check_numbers(f"synthetic-{size}", numeric(size))
        if args.published:
            for name, digest in SOURCES.items():
                data = (ROOT / "tmp" / "kline-rag-layout" / name).read_bytes()
                check(hashlib.sha256(data).hexdigest() == digest, "Source page changed")
                check_numbers(name, data)


if __name__ == "__main__":
    run()
