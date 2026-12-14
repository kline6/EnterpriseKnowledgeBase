"""REST verification on one *new* KB of a pinned disposable local kline-ragqa container.

Pass --container NAME --id PREFIX --port LOOPBACK_PORT. Requires the two offline NIST fixtures
under tmp/kline-rag-layout and a synthetic backend.json login. No live or hosted credentials.
"""
import argparse
import base64
import hashlib
import io
import json
import time
from pathlib import Path

from Crypto.Cipher import PKCS1_v1_5
from Crypto.PublicKey import RSA
from pypdf import PdfReader, PdfWriter
from verify_public_rag import LOCAL_MODEL, Run, check, docker, uuid


def login(ctx):
    fixture = json.loads(docker("exec", ctx.cid, "cat", "/run/qa-only/backend.json"))
    payload = {k: fixture[k] for k in ("username", "password")}
    key = RSA.import_key(ctx.api("GET", "profile")["rsa"])
    cipher = PKCS1_v1_5.new(key).encrypt(json.dumps({**payload, "captcha": ""}).encode())
    response = ctx.api("POST", "user/login", json={
        "username": payload["username"], "encryptedData": base64.b64encode(cipher).decode(),
    })
    ctx.session.headers["Authorization"] = "Bearer " + response["token"]


def run(ctx, expect_ocr=False):
    inputs = Path(__file__).resolve().parents[1] / "tmp" / "kline-rag-layout"
    scan = inputs / "NIST-C3-image-only.pdf"
    real = inputs / "NIST-C3-C4-text.pdf"
    files = {}
    for path, expected in (
        (scan, "fff62f75b2521c24b0143f7311cdc4e57f1a86362f357bf268efce00a2939b48"),
        (real, "ee618ce6bdd65c7459878294dc5a577b058e6e8873ded490cac9a5c939e295d5"),
    ):
        files[path] = path.read_bytes()
        check(hashlib.sha256(files[path]).hexdigest() == expected, "Expected the pinned public NIST fixture")
    login(ctx)
    kid = ctx.create("Preview lifecycle")
    prefix = ctx.path(kid, "document")

    def upload(*paths):
        return ctx.api("POST", prefix + "/split",
                       files=[("file", (f.name, files[f], "application/pdf")) for f in paths],
                       data={"limit": "4096", "with_filter": "false"})

    def check_counts(docs, sources, pending, linked):
        state = ctx.read(f"""SELECT json_build_object(
          'docs',(SELECT count(*) FROM document WHERE knowledge_id='{kid}'),
          'sources',(SELECT count(*) FROM file WHERE source_id='{kid}' AND source_type='KNOWLEDGE'),
          'pending',(SELECT count(*) FROM file WHERE source_id='{kid}' AND meta ? 'kline_split_preview_v1'),
          'linked',(SELECT count(*) FROM file WHERE source_type='DOCUMENT' AND source_id IN
                                    (SELECT id::text FROM document WHERE knowledge_id='{kid}')))""")
        print("state", state, flush=True)
        check(state == dict(docs=docs, sources=sources, pending=pending, linked=linked), "wrong inventory")

    def pair(item):
        return {k: uuid(item[k]) for k in ("source_file_id", "preview_id")}

    def discard(*parts):
        return ctx.api("POST", prefix + "/discard_preview",
                       json={"previews": [pair(item) for item in parts]})["discarded"]

    zero, = upload(scan)
    if expect_ocr:
        words = ("quetta", "ronna", "ronto", "quecto")
        extracted = " ".join(row["content"] for row in zero.get("content", [])).lower()
        terms = [word for word in words if word in extracted]
        check(len(terms) >= 2 and zero.get("ocr", {}).get("pages") == [1]
              and "ocr_applied" in zero.get("warnings", []), "Local scan text missing")
        check_counts(0, 1, 1, 0)
        check(discard(zero) == 1 and discard(zero) == 0, "OCR preview cannot be cancelled exactly once")
        print("PASS scan recovers real NIST text; no duplicate page image", flush=True)
    else:
        check(zero.get("content") == [] and "ocr_required" in zero.get("warnings", []), "scan not flagged")
        check(not zero.get("preview_id") and not zero.get("source_file_id"), "scan returned raw file reference")
        print("PASS unavailable OCR returns warning with no source or image rows", flush=True)
    check_counts(0, 0, 0, 0)

    one, two = upload(real, real)
    check(one["content"] and two["content"] and pair(one) != pair(two), "multi-file identity")
    check_counts(0, 2, 2, 0)
    check(discard(one) == 1 and discard(one) == 0, "discard not idempotent")
    check_counts(0, 1, 1, 0)
    print("PASS identical names/content exact idempotent cancellation", flush=True)

    batch = [dict(name=two["name"], paragraphs=two["content"], source_file_id=two["source_file_id"])]
    created = ctx.api("PUT", prefix + "/batch_create", json=batch)
    did = uuid(created[0]["id"])
    check(discard(one, two) == 0, "committed source was discarded")
    check_counts(1, 1, 0, 1)
    saved = ctx.api("GET", prefix + "/" + did + "/download_source_file", raw=True)
    check(saved == files[real], "byte-for-byte source download mismatch")
    print("PASS retained committed source and readback", flush=True)

    if expect_ocr:
        def persist_and_check(item, original):
            paragraphs = item["content"]
            commit = [dict(name=item["name"], paragraphs=paragraphs, source_file_id=pair(item)["source_file_id"])]
            doc, = ctx.api("PUT", prefix + "/batch_create", json=commit)
            did = uuid(doc["id"])
            deadline = time.monotonic() + 210
            while True:
                records = ctx.api("GET", prefix + "/1/30")["records"]
                row, = [value for value in records if uuid(value["id"]) == did]
                check(not row["status"].endswith("3"), "OCR document indexing failed")
                if row["status"].endswith("2"):
                    break
                check(time.monotonic() < deadline, "OCR document indexing timed out")
                time.sleep(2)
            saved = ctx.api("GET", prefix + "/" + did + "/paragraph")
            check([(r["title"], r["content"]) for r in saved] == [(r["title"], r["content"]) for r in paragraphs],
                  "Stored scan content differs from reviewed preview")
            check_counts(1, 1, 0, 1)
            check(ctx.api("GET", prefix + "/" + did + "/download_source_file", raw=True) == original,
                  "Original PDF changed")
            raw = ctx.snapshot(kid)
            check(raw["hnsw"] and raw["vectors"] and all(uuid(v["document_id"]) == did and v["dims"] == 768
                                                        for v in raw["vectors"]), "Missing live vectors from the scan")
            return did, len(saved), len(raw["vectors"])

        def retrieved(query, expected):
            hits = ctx.hit(kid, query, "blend", 3, 0.1)
            return any(uuid(h["document_id"]) == did and expected(h) for h in hits)

        ocr_query = "Which SI prefixes describe the largest and smallest powers of ten?"
        ocr_evidence = lambda h: any(t in h["content"].lower() for t in terms[:2]) and "(OCR)" in h["title"]
        # Keep the source isolated: the native copy cannot prove the raster document was indexed.
        kid = ctx.create("NIST OCR index")
        prefix = ctx.path(kid, "document")
        recognized, = upload(scan)
        check(recognized["content"] and recognized.get("ocr", {}).get("pages") == [1],
              "OCR preview could not be repeated")
        did, segments, vectors = persist_and_check(recognized, files[scan])
        check(retrieved(ocr_query, ocr_evidence), "Search did not return OCR evidence with page provenance")
        print(f"PASS OCR-only search: {segments} segments, {vectors} real vectors, byte-identical original", flush=True)

        # Same file, two independently searchable content types: scan first, native second.
        mixed = Path("NIST-C3-C4-mixed.pdf")
        writer = PdfWriter()
        writer.add_page(PdfReader(io.BytesIO(files[scan])).pages[0])
        writer.add_page(PdfReader(io.BytesIO(files[real])).pages[1])
        buf = io.BytesIO()
        writer.write(buf)
        files[mixed] = buf.getvalue()
        kid = ctx.create("NIST mixed PDF index")
        prefix = ctx.path(kid, "document")
        recognized, = upload(mixed)
        check(recognized.get("ocr", {}).get("pages") == [1]
              and any("10 millimeters" in p["content"] for p in recognized["content"]),
              "Either the native or raster page was lost in a mixed PDF")
        did, segments, vectors = persist_and_check(recognized, files[mixed])
        check(retrieved(ocr_query, ocr_evidence), "Mixed PDF is missing OCR evidence after search")
        check(retrieved("How many millimeters are in one centimeter?",
                        lambda h: "10 millimeters" in h["content"] and "(OCR)" not in h["title"]),
              "Mixed PDF is missing native evidence after search")
        print(f"PASS mixed PDF search (2/2 evidence types): {segments} segments, {vectors} real vectors", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--port", required=True, type=int)
    parser.set_defaults(model=LOCAL_MODEL)
    parser.add_argument("--expect-ocr", action="store_true", help="require OCR preview, commit, vectors and actual search")
    args = parser.parse_args()
    run(Run(args), args.expect_ocr)
