"""Second independent hybrid-page controls: new NASA content, no customer inputs.

Run offline by default, with OCR explicitly disabled for the native-text baseline.
The approved live run verifies preview/discard only, not ingestion or generation.
"""
import argparse
import hashlib
import io
import os
import re
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import IndirectObject

from verify_public_rag import Run, LOCAL_MODEL, uuid, check, emit
from verify_unseen_scans import DEFAULT_FONT, ROOT, add_text, compact
from verify_unseen_rag import login, own_kb

# Freshly written labels and test layout, not reproductions of NASA materials.
# https://science.nasa.gov/missions/hubble/historical-milestones-of-the-hubble-project/
# https://science.nasa.gov/mission/webb/fact-sheet/
PIXELS = {
    "en": ("Synthetic scan: Hubble history", "Discovery carried the Hubble telescope.",
           "Mission identifier: STS-31", "Launch date: 1990-04-24", "Deployment: 1990-04-25"),
    "sc": ("合成扫描件：太空望远镜", "韦布空间望远镜用于红外观测。", "发射日期：2021年12月25日。",
           "运行位置距地球约150万公里。", "资料来源：美国国家航空航天局。"),
    "tc": ("合成掃描件：太空任務", "發現號搭載哈伯太空望遠鏡。", "任務編號：STS-31。",
           "發射日期：1990年4月24日。", "部署日期：1990年4月25日。"),
    "dup": ("Synthetic test sheet", "Hubble was deployed on 1990-04-25"),
    "white": (),
}
EXPECT = {
    "en": ("Discovery", "STS-31", "1990-04-24", "1990-04-25"),
    "sc": ("韦布空间望远镜", "红外观测", "2021年12月25日", "150万公里"),
    "tc": ("發現號", "哈伯太空望遠鏡", "1990年4月24日", "1990年4月25日"),
}
LABELS = {"en": "eng", "zh-Hans": "eng+chi_sim", "zh-Hant": "eng+chi_tra", "auto": "eng+chi_sim"}
# Body, selectable heading, selectable footer; one tuple per physical page.
# The duplicate control has existing native text, not an additional fact.
SCENES = {
    "header": ("en", [("en", "Synthetic exhibit AX", "")]),
    "footer": ("zh-Hans", [("sc", "", "Synthetic exhibit BY")]),
    "both": ("zh-Hant", [("tc", "Synthetic exhibit CZ", "Synthetic leaf DD")]),
    "book": ("auto", [("en", "Synthetic exhibit EK", ""), ("native", "Native interlude FL", ""),
                      ("sc", "", "Synthetic exhibit GM")]),
    "blank-body": ("en", [("white", "Synthetic exhibit HN", "")]),
    "dup-body": ("en", [("dup", "Synthetic test sheet", "Hubble was deployed on 1990-04-25")]),
    "selected-hant": ("zh-Hant", [("tc", "", "")]),
    "selected-hans": ("zh-Hans", [("sc", "", "")]),
    "native-only": ("auto", [("native", "Synthetic native example JP", "")]),
}


def packets():
    check(hashlib.sha256(DEFAULT_FONT.read_bytes()).hexdigest() ==
          "763146584cf0710223441356b4395e279021b0806c196614377a7a0174ae074a", "Test font mismatch")
    face = ImageFont.truetype(str(DEFAULT_FONT), 52)
    face.set_variation_by_axes([400])
    for case, (lang, specs) in SCENES.items():
        writer = PdfWriter()
        for kind, top, bottom in specs:
            if kind == "native":
                page = writer.add_blank_page(594, 432)
            else:
                page_image = Image.new("RGB", (1650, 1200), "white")
                pen = ImageDraw.Draw(page_image)
                for idx, line in enumerate(PIXELS[kind]):
                    check(pen.textlength(line, font=face) < 1410, "Unexpected clipping")
                    pen.text((110, 198 + idx * 153), line, font=face, fill="black")
                data = io.BytesIO()
                page_image.save(data, format="PDF", quality=95, resolution=200)
                page = writer.add_page(PdfReader(data).pages[0])
            if top:
                add_text(page, top)
            if bottom:
                add_text(page, bottom)
                stream = page.get_contents()
                addr = b"1 0 0 1 38 404 Tm (" + bottom.encode("ascii") + b")"
                check(stream.get_data().count(addr) == 1, "Unclear native footer")
                stream.set_data(stream.get_data().replace(addr, addr.replace(b" 404 ", b" 24 ")))
                page.replace_contents(stream)
        output = io.BytesIO()
        writer.write(output)
        for page, (kind, top, bottom) in zip(PdfReader(output).pages, specs, strict=True):
            check(isinstance(page.raw_get("/Contents"), IndirectObject), "Page stream must be indirect")
            check(compact(page.extract_text()) == compact(top + bottom), "Native scan leakage")
            check(len(page.images) == (0 if kind == "native" else 1), "Unexpected bitmap count")
        yield case, lang, specs, output.getvalue()


def evaluate(case, lang, specs, result):
    rows = result["content"]
    info = result.get("ocr") or {}
    plain = compact(re.sub(r"!\[[^\]]*\]\([^)]*\)", "", "\n".join(r["content"] for r in rows)))
    needed, hybrid, facts, native, positions, titles = [], [], [], [], [], []
    for page, (kind, top, bottom) in enumerate(specs, 1):
        native.extend(compact(s) for s in (top, bottom) if s)
        if kind in EXPECT:
            needed.append(page)
            if top or bottom:
                hybrid.append(page)
            facts.extend(EXPECT[kind])
            positions.append(plain.find(compact(EXPECT[kind][0])))
            cited = compact(" ".join(r["content"] for r in rows
                                    if (r.get("title") or "").startswith(f"PDF p. {page} (OCR)")))
            titles.append(all(compact(v) in cited for v in EXPECT[kind]))
        elif kind == "native":
            positions.append(plain.find(compact(top)))
    retained = all(plain.count(key) == 1 for key in native)
    absent = [t for t in facts if compact(t) not in plain]
    ordered = all(n >= 0 for n in positions) and positions == sorted(positions)
    duplicate = case == "dup-body" and plain.count("1990-04-25") != 1
    reported = info.get("pages", [])
    applied = "ocr_applied" in result.get("warnings", [])
    correct = (reported == needed and info.get("hybrid_pages", []) == hybrid and applied == bool(needed)
               and (not needed or info.get("language") == LABELS[lang]))
    ok = not absent and retained and not duplicate and ordered and all(titles) and correct
    return dict(case=case, ok=ok, anchors=len(facts), found=len(facts) - len(absent), missing=absent,
                native_once=retained, duplicate_date=duplicate, ordered=ordered, cited=all(titles),
                applied=reported, hybrid=info.get("hybrid_pages", []), review=info.get("review_pages", []),
                language=info.get("language"), warnings=result.get("warnings", []))


def exercise(suite, preview):
    rows = []
    for case, lang, specs, data in suite:
        result = preview(case + ".pdf", data, lang)
        row = evaluate(case, lang, specs, result)
        rows.append(row)
        emit("HYBRID", row)
    emit("TOTAL", dict(files=len(rows), passed=sum(r["ok"] for r in rows),
                       anchors=sum(r["anchors"] for r in rows), found=sum(r["found"] for r in rows),
                       native_once=sum(r["native_once"] for r in rows)))
    return all(r["ok"] for r in rows)


def baseline(suite):
    sys.path.insert(0, str(ROOT / "apps"))
    from django.conf import settings
    settings.configure(USE_I18N=False)
    model = ModuleType("knowledge.models")
    model.File = SimpleNamespace
    with patch.dict(sys.modules, {"knowledge.models": model}), patch.dict(os.environ, KLINE_PDF_OCR_ENABLED="false"):
        from common.handle.impl.text.pdf_split_handle import PdfSplitHandle
        def preview(name, data, _language):
            upload = io.BytesIO(data)
            upload.name = name
            return PdfSplitHandle().handle(upload, [], False, 4096, lambda f: f.getvalue(), lambda _: None)
        return exercise(suite, preview)


def verify(args, suite):
    run = Run(args)
    try:
        login(run)
        kid = own_kb(run, "scan")
        path = run.path(kid, "document")
        def preview(name, data, language):
            row, = run.api("POST", path + "/split", files=[("file", (name, data, "application/pdf"))],
                           data={"limit": "4096", "with_filter": "false", "ocr_language": language})
            check(row["name"] == name, "Unexpected preview")
            if row.get("content"):
                pair = {k: uuid(row[k]) for k in ("source_file_id", "preview_id")}
                check(run.api("POST", path + "/discard_preview",
                              json={"previews": [pair]})["discarded"] == 1, "Preview not returned")
            else:
                check(not row.get("source_file_id") and not row.get("preview_id"), "Phantom preview")
            return row
        ok = exercise(suite, preview)
        check(run.api("GET", path + "/1/30")["total"] == 0, "Preview created documents")
        return ok
    finally:
        run.session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container")
    parser.add_argument("--id")
    parser.add_argument("--port", type=int)
    parser.set_defaults(model=LOCAL_MODEL)
    options = parser.parse_args()
    batch = list(packets())
    digest = hashlib.sha256(b"".join(data for _, _, _, data in batch)).hexdigest()
    emit("HYBRID_SHA256", digest)
    check(digest == "3dae4aea0c6d9a657b313c2486174f5c401773736595bcd6035389ba93f02158", "Test PDFs changed; rebaseline explicitly")
    if any((options.container, options.id, options.port)):
        check(all((options.container, options.id, options.port)) and options.port != 14495,
              "Only the authorized disposable loopback port is supported")
        raise SystemExit(0 if verify(options, batch) else 1)
    baseline(batch)
