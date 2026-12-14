"""Check per-upload OCR profiles and native/scan provenance on one new, isolated QA KB.

Requires the pinned public development PDFs, disposable kline-ragqa container and local
embedding model. No hosted LLM, shared DB, browser session or production credentials.
"""
import argparse
import hashlib
import time
from pathlib import Path

from verify_preview_http import login
from verify_public_rag import LOCAL_MODEL, Run, check, uuid


ROOT = Path(__file__).resolve().parents[1] / "tmp"
FIXTURES = {
    "hybrid-dev.pdf": "1a57b80c94fa3194d6d9212f13e3620d3ac803ec6ef9eebe404517c8760cd6f3",
    "traditional-dev.pdf": "f2d71da6505f89bd7179842f175ac057e55874e6653a51859d5589e95b3f1a57",
    "mixed-dev.pdf": "7f15f389c4f3cedbdce0c41c4a246ddacb605a94d234ecd1163683528736505d",
    "NIST-C3-image-only.pdf": "fff62f75b2521c24b0143f7311cdc4e57f1a86362f357bf268efce00a2939b48",
}


def run(ctx):
    files = {}
    for name, digest in FIXTURES.items():
        folder = "kline-rag-layout" if name.startswith("NIST") else "kline-rag-ocr-dev"
        raw = (ROOT / folder / name).read_bytes()
        check(hashlib.sha256(raw).hexdigest() == digest, "Unexpected OCR fixture")
        files[name] = raw
    login(ctx)
    kid = ctx.create("OCR profiles and provenance")
    prefix = ctx.path(kid, "document")

    def split(name, profile, expected_language, terms):
        data = {"limit": "1024", "with_filter": "false"}
        if profile:
            data["ocr_language"] = profile
        started = time.monotonic()
        item, = ctx.api("POST", prefix + "/split", files=[("file", (name, files[name], "application/pdf"))],
                        data=data)
        elapsed = round(time.monotonic() - started, 3)
        meta = item["ocr"]
        normalized = "".join("".join(row["content"].split()) for row in item["content"])
        matched = [term for term in terms if term in normalized]
        print(name, "profile", profile or "default", meta, "terms", len(matched), "/", len(terms),
              "seconds", elapsed, flush=True)
        check(meta["language"] == expected_language and "ocr_applied" in item["warnings"],
              "Incorrect OCR language or missing review notice")
        check(len(matched) == len(terms), "One or more OCR text anchors missing")
        return item

    def discard(item, expected):
        pair = {key: uuid(item[key]) for key in ("source_file_id", "preview_id")}
        result = ctx.api("POST", prefix + "/discard_preview", json={"previews": [pair]})
        check(result["discarded"] == expected, "Wrong preview lifecycle")

    traditional = split("traditional-dev.pdf", "zh-Hant", "eng+chi_tra", ["勇氣號", "任務編號", "2003-06-10", "7.73"])
    discard(traditional, 1)
    english = split("mixed-dev.pdf", "en", "eng", ["MER-B", "2018-06-10", "MeridianiPlanum", "10millimeters"])
    discard(english, 1)
    numeric = split("NIST-C3-image-only.pdf", None, "eng+chi_sim", ["quetta", "ronna", "ronto", "quecto"])
    check("pdf_numeric_review" in numeric["warnings"] and numeric["ocr"]["numeric_review_pages"] == [1],
          "Numeric risks not disclosed")
    discard(numeric, 1)
    hybrid = split("hybrid-dev.pdf", "zh-Hans", "eng+chi_sim", [
        "EngineeringsampleHEADER724", "勇气号火星车", "任务编号", "MER-A",
        "2003-06-10", "7.73", "MER-B", "MeridianiPlanum", "2018-06-10", "DataarchiveFOOTER315",
    ])
    check(hybrid["ocr"]["hybrid_pages"] == hybrid["ocr"]["pages"] == [1, 2]
          and not hybrid["ocr"]["review_pages"] and not hybrid["ocr"]["skipped_pages"], "Wrong hybrid page accounting")
    paragraphs = hybrid["content"]
    titles = ["PDF p. 1 (native)", "PDF p. 1 (OCR)", "PDF p. 2 (OCR)", "PDF p. 2 (native)"]
    check([row["title"] for row in paragraphs] == titles, "Wrong source labels or page order")
    for native in ("Engineering sample HEADER 724", "Data archive FOOTER 315"):
        check(sum(row["content"].count(native) for row in paragraphs) == 1, "Repeated native line")
    payload = [{"name": hybrid["name"], "source_file_id": uuid(hybrid["source_file_id"]), "paragraphs": paragraphs}]
    doc, = ctx.api("PUT", prefix + "/batch_create", json=payload)
    did = uuid(doc["id"])
    discard(hybrid, 0)
    deadline = time.monotonic() + 180
    while True:
        records = ctx.api("GET", prefix + "/1/30")["records"]
        row, = [row for row in records if uuid(row["id"]) == did]
        check(not row["status"].endswith("3"), "Hybrid document indexing failed")
        if row["status"].endswith("2"):
            break
        check(time.monotonic() < deadline, "Hybrid document indexing timed out")
        time.sleep(2)
    saved = ctx.api("GET", prefix + "/" + did + "/paragraph")
    check([(p["title"], p["content"]) for p in saved] == [(p["title"], p["content"]) for p in paragraphs],
          "Reviewed hybrid text or provenance changed on save")
    check(ctx.api("GET", prefix + "/" + did + "/download_source_file", raw=True) == files["hybrid-dev.pdf"],
          "Original byte-for-byte PDF mismatch")
    snap = ctx.snapshot(kid)
    check(snap["docs"] == snap["sources"] == snap["linked"] == 1, "Redundant raster or pending source left behind")
    check(snap["hnsw"] and snap["vectors"] and all(v["dims"] == 768 and uuid(v["document_id"]) == did
                                                 for v in snap["vectors"]), "Hybrid embeddings missing")
    print("PASS persisted", len(saved), "paragraphs", len(snap["vectors"]), "vectors, exact PDF", flush=True)
    for query, title, anchor in [
        ("Engineering sample HEADER 724", titles[0], "HEADER 724"),
        ("勇气号火星车实际行驶里程", titles[1], "7.73"),
        ("Where did Opportunity land?", titles[2], "Meridiani Planum"),
        ("Data archive FOOTER 315", titles[3], "FOOTER 315"),
    ]:
        hits = ctx.hit(kid, query, "blend", 3, 0.1)
        rank = next((n for n, h in enumerate(hits, 1)
                     if uuid(h["document_id"]) == did and h["title"] == title and anchor in h["content"]), None)
        print("Live retrieval", title, "rank", rank, flush=True)
        check(rank is not None, "Missing hybrid retrieval evidence")
    check(not ctx.issues, "Hit ranking changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.set_defaults(model=LOCAL_MODEL)
    args = parser.parse_args()
    check(args.port not in {8080, 10902, 14495}, "Refuse any non-test or reserved port")
    run(Run(args))
