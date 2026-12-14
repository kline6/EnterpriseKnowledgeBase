"""Live public corpus QA: loopback REST plus read-only checks in a disposable Docker DB.

Only use a freshly provisioned kline-ragqa-* container with a locally verified
embedding model and a synthetic /run/qa-only/database.json login. No app secrets,
shared Postgres, or writes outside this run's own knowledge bases. The container
owner removes all test state after the downstream application review.
"""

import argparse
import base64
import hashlib
import json
import re
import secrets
import subprocess
import time
from pathlib import Path
from uuid import UUID

import requests
from Crypto.Cipher import PKCS1_v1_5
from Crypto.PublicKey import RSA

CORPUS = Path(__file__).resolve().parent / "fixtures" / "rag-public"
PUBLIC_FILES = ("si-prefixes.md", "voyager-encounters.md", "voyager-interstellar.md")
PATH = "workspace/default/knowledge"
LOCAL_MODEL = "42f63a3d-427e-11ef-b3ec-a8a1595801ab"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def emit(label, value):
    print(label, json.dumps(value, ensure_ascii=False), flush=True)


def uuid(value):
    return str(UUID(value))


def docker(*args):
    return subprocess.run(
        ["docker", "--context", "desktop-linux", *args],
        check=True, capture_output=True, timeout=35,
    ).stdout.decode("utf-8").strip()


def normal(text):
    return re.sub(r"\s+", "", text)


def facts(item, hit):
    if hit["document_name"] != item["file"]:
        return False
    return all(
        (re.search(r"(?<![a-zA-Z])q(?![a-zA-Z])", hit["content"]) if fact == "q" else fact in hit["content"])
        for fact in item["expected"]
    )


def sections(raw):
    return [
        (part.split("\n", 1)[0].strip(), part.split("\n", 1)[1].strip())
        for part in re.split(r"^## ", raw.decode("utf-8-sig").replace("\r\n", "\n"), flags=re.M) if part.strip()
    ]


def verified_leader(query, hit, rules):
    """An allowed first-place exception must be justified by the actual KB and visible source."""
    def literal(term, text):
        left = r"(?<!\w)(?<!\w[./+-])" if term[0].isascii() else ""
        right = r"(?!\w|[./+-]\w)" if term[-1].isascii() else ""
        return re.search(left + re.escape(term) + right, text, re.ASCII)

    source = re.sub(r"https?://\S+", "", (hit.get("title") or "") + "\n" + hit["content"][:8192], flags=re.I)
    return any(all(literal(rule[key][0], source) and any(literal(term, query) for term in rule[key])
                   for key in ("entity", "topic")) for rule in rules)


class Run:
    def __init__(self, args):
        check(re.fullmatch(r"kline-ragqa-[a-z0-9]{8,20}", args.container), "QA container required")
        check(re.fullmatch(r"[a-f0-9]{12,64}", args.id), "Pin the disposable container ID")
        check(1024 <= args.port < 65536 and args.port not in (8080, 10902), "Not a QA port")
        identity = docker("inspect", "--format", "{{.Id}} {{.State.Running}}", args.container)
        self.cid, state = identity.split()
        check(self.cid.startswith(args.id) and state == "true", "Container identity or state changed")
        ports = docker("port", self.cid).splitlines()
        check(any(p.endswith(f" -> 127.0.0.1:{args.port}") for p in ports), "QA port not published on loopback")
        self.url = f"http://127.0.0.1:{args.port}/admin/api/"
        self.session = requests.Session()
        self.session.trust_env = False
        self.created = set()
        self.issues = []
        self.samples = []
        self.model = uuid(args.model)
        self.label = secrets.token_hex(4)

    def api(self, method, path, raw=False, **kwargs):
        r = self.session.request(method, self.url + path, allow_redirects=False, timeout=180, **kwargs)
        check(r.status_code == 200, f"{method} {path}: HTTP {r.status_code}")
        if raw:
            return r.content
        result = r.json()
        if result["code"] != 200:
            message = str(result.get("message", ""))
            categories = ("permission", "not exist", "validation", "resource", "workspace", "folder",
                          "model", "column", "relation", "constraint", "denied", "权限", "不存", "校验", "模型")
            flags = [part for part in categories if part in message.lower()]
            raise AssertionError(f"{method} {path}: code {result['code']}, category: {flags}")
        return result.get("data")

    def login(self):
        account = json.loads(docker("exec", self.cid, "cat", "/run/qa-only/database.json"))
        form = {key: account[key] for key in ("username", "password")}
        public = RSA.import_key(self.api("GET", "profile")["rsa"])
        cipher = PKCS1_v1_5.new(public).encrypt(json.dumps({**form, "captcha": ""}).encode())
        login = self.api("POST", "user/login", json={
            "username": form["username"], "encryptedData": base64.b64encode(cipher).decode(),
        })
        self.session.headers["Authorization"] = "Bearer " + login["token"]

    def read(self, sql):
        return json.loads(docker(
            "exec", self.cid, "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", "root", "-d", "kline",
            "-Atc", "BEGIN READ ONLY; " + sql + "; COMMIT;",
        ))

    def create(self, purpose):
        name = f"Kline RAG · {purpose} {self.label}"
        emit("CREATING", name)
        data = self.api("POST", PATH + "/base", json={
            "name": name, "desc": "NASA / NIST public facts, isolated QA",
            "folder_id": "default", "embedding_model_id": self.model,
        })
        kid = uuid(data["id"])
        check(data["name"] == name and data["document_count"] == 0, "New workspace KB not empty")
        check(data["embedding_model_id"] == self.model, "Model mismatch")
        self.created.add(kid)
        emit("KB", {"name": name, "id": kid})
        return kid

    def resume(self, value, recheck=False):
        kid = uuid(value)
        own_id = uuid(self.api("GET", "user/profile")["id"])
        result = self.read(f"""
            SELECT coalesce((SELECT json_build_object(
                'name', name, 'docs', (SELECT count(*) FROM document WHERE knowledge_id='{kid}'),
                'sources', (SELECT count(*) FROM file WHERE source_id='{kid}'))
                FROM knowledge WHERE id='{kid}' AND user_id='{own_id}' AND workspace_id='default'
                AND embedding_model_id='{self.model}' AND "desc"='NASA / NIST public facts, isolated QA'),
                '{{}}'::json)
        """)
        check(re.fullmatch(r"Kline RAG · 公共事实核验 [0-9a-f]{8}", result.get("name", "")),
              "Not an owned QA corpus")
        expected = len(PUBLIC_FILES) if recheck else 0
        check(result["docs"] == result["sources"] == expected, "QA corpus state mismatch; refuse to repeat upload")
        self.created.add(kid)
        emit("RECHECK" if recheck else "RESUME_EMPTY", {"name": result["name"], "id": kid})
        return kid

    def path(self, kid, suffix):
        check(kid in self.created, "Refuse to use a pre-existing knowledge base")
        return f"{PATH}/{kid}/{suffix}"

    def split(self, kid, files):
        prefix = self.path(kid, "document")
        options = self.api("GET", prefix + "/split_pattern")
        pattern = next(t["value"] for t in options if t["key"] == "##")
        parts = self.api("POST", prefix + "/split", files=[
            ("file", (name, raw, "text/markdown")) for name, raw in files.items()
        ], data={"limit": "4096", "with_filter": "false", "patterns": pattern})
        check(len(parts) == len(files), "Split response missing files")
        payload = []
        for doc in parts:
            rows = doc["content"]
            name = doc["name"]
            wanted = sections(files[name])
            parsed = [(p["title"].strip(), p["content"].strip()) for p in rows]
            check(parsed == wanted and len(rows) > 0, f"Split changed headings, URLs, or content: {name}")
            payload.append({"name": name, "paragraphs": rows, "source_file_id": uuid(doc["source_file_id"])})
        emit("SPLIT", {item["name"]: [len(p["content"]) for p in item["paragraphs"]] for item in payload})
        return payload

    def add(self, kid, files):
        payload = self.split(kid, files)
        prefix = self.path(kid, "document")
        docs = self.api("PUT", prefix + "/batch_create", json=payload)
        return self.verify_saved(kid, files, docs)

    def verify_saved(self, kid, files, docs=None):
        prefix = self.path(kid, "document")
        if docs is None:
            docs = self.api("GET", prefix + "/1/30")["records"]
        check(len(docs) == len(files) and {d["name"] for d in docs} == set(files), "Missing saved document")
        started = time.monotonic()
        ids = {uuid(d["id"]) for d in docs}
        last = None
        while True:
            page = self.api("GET", prefix + "/1/30")
            active = [d for d in page["records"] if d["id"] in ids]
            status = {d["name"]: d["status"] for d in active}
            check(len(active) == len(ids), "Saved document not visible on reread")
            if status != last:
                emit("STATUS", status)
                last = status
            check(not any(s.endswith("3") for s in status.values()), "Document vectorization failed")
            if all(s.endswith("2") for s in status.values()):
                break
            check(time.monotonic() - started < 300, "Embedding worker timeout")
            time.sleep(2)
        for d in active:
            expected = sections(files[d["name"]])
            check(d["paragraph_count"] == len(expected) and d["is_active"], "Document count/availability mismatch")
            ps = self.api("GET", prefix + "/" + uuid(d["id"]) + "/paragraph")
            check([p["position"] for p in ps] == list(range(1, len(expected) + 1)), "Section positions changed")
            check([(p["title"].strip(), p["content"].strip()) for p in ps] == sections(files[d["name"]]),
                  "Persisted sections differ from file")
            check(d["char_length"] == sum(len(p["content"]) for p in ps), "Stored char_length does not match")
            downloaded = self.api("GET", prefix + "/" + uuid(d["id"]) + "/download_source_file", raw=True)
            check(downloaded == files[d["name"]], f"Source download mismatch: {d['name']}")
            d["paragraphs"] = ps
        emit("PERSISTED", {"docs": len(active), "sections": sum(len(doc["paragraphs"]) for doc in active), "download_bytes_match": True,
                           "index_wait_s": round(time.monotonic() - started, 2)})
        return active

    def snapshot(self, kid):
        self.path(kid, "")
        kid = uuid(kid)
        snapshot = self.read(f"""
            SELECT json_build_object(
              'rows', (SELECT coalesce(json_agg(p), '[]') FROM (
                SELECT id, document_id, position, content, chunks, status, is_active
                FROM paragraph WHERE knowledge_id='{kid}' ORDER BY document_id,position
              ) p),
              'vectors', (SELECT coalesce(json_agg(e), '[]') FROM (
                SELECT paragraph_id, document_id, source_type, is_active,
                       vector_dims(embedding) AS dims, md5(embedding::text) AS fp,
                       length(search_vector) AS terms, vector_norm(embedding) AS norm,
                       meta->>'provider' AS provider, meta->>'model' AS model,
                       meta->>'model_id' AS model_id, meta->>'dim' AS dim
                FROM embedding WHERE knowledge_id='{kid}' ORDER BY paragraph_id,id
              ) e),
              'local', (SELECT json_build_object('id', m.id, 'provider', m.provider,
                 'model', CASE WHEN m.model_name ~ '^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)?$' THEN m.model_name
                               ELSE 'sha256:' || encode(sha256(convert_to(m.model_name, 'UTF8')), 'hex') END)
                 FROM knowledge k JOIN model m ON k.embedding_model_id = m.id
                 WHERE k.id='{kid}' AND m.id='{self.model}' AND m.provider='model_local_provider'),
              'hnsw', EXISTS(SELECT 1 FROM pg_index i JOIN pg_class c ON i.indexrelid=c.oid
                WHERE c.relname='embedding_hnsw_idx_{kid}' AND i.indisvalid AND i.indisready),
              'docs', (SELECT count(*) FROM document WHERE knowledge_id='{kid}'),
              'sources', (SELECT count(*) FROM file WHERE source_id='{kid}'),
              'linked', (SELECT count(*) FROM file WHERE source_id IN
                (SELECT id::text FROM document WHERE knowledge_id='{kid}'))
            )
        """)
        return snapshot

    def assert_index(self, kid, docs):
        snap = self.snapshot(kid)
        check(snap["docs"] == snap["sources"] == snap["linked"] == len(docs), "Source association count")
        originals = {p["id"]: p for row in docs for p in row["paragraphs"]}
        check(set(originals) == {p["id"] for p in snap["rows"]}, "Paragraph persistence")
        check(set(originals) == {e["paragraph_id"] for e in snap["vectors"]}, "Missing or orphan vectors")
        for row in snap["rows"]:
            check(row["content"] == originals[row["id"]]["content"], "PostgreSQL content mismatch")
            check(row["status"].endswith("2"), "Paragraph indexing did not succeed")
            check(normal("".join(row["chunks"])) == normal(row["content"]), "Chunk order/data loss")
            vec = [v for v in snap["vectors"] if v["paragraph_id"] == row["id"]]
            check(len(vec) == len(row["chunks"]), "Unexpected vectors per chunk")
            check(all(v["document_id"] == row["document_id"] and v["source_type"] == "1"
                      and v["terms"] > 0 and v["is_active"] for v in vec), "Vector metadata mismatch")
        dims = sorted({v["dims"] for v in snap["vectors"]})
        check(len(dims) == 1 and dims[0] > 1, "Vector dimensions")
        local = snap["local"]
        check(local and all(v["model_id"] == local["id"] and v["provider"] == local["provider"]
                            and v["model"] == local["model"] and int(v["dim"]) == v["dims"]
                            for v in snap["vectors"]), "Mismatch between stored vector metadata and KB model")
        norms = [v["norm"] for v in snap["vectors"]]
        check(all(0.999 < x < 1.001 for x in norms), "Expected normalized local embedding")
        emit("LOCAL", {"provider": local["provider"], "model": local["model"],
                       "norm_range": [min(norms), max(norms)]})
        emit("INDEX", {"dims": dims, "vectors": len(snap["vectors"]), "hnsw": snap["hnsw"],
                       "chunks": [[len(c) for c in p["chunks"]] for p in snap["rows"]]})
        check(snap["hnsw"], "Knowledge-specific HNSW index missing")
        return snap

    def hit(self, kid, query, mode="embedding", n=3, threshold=0.1):
        start = time.monotonic()
        hits = self.api("POST", self.path(kid, "hit_test"), json={
            "query_text": query, "top_number": n, "similarity": threshold, "search_mode": mode,
        })
        self.samples.append(round((time.monotonic() - start) * 1000))
        check(len(hits) <= n and len({h["id"] for h in hits}) == len(hits), "Top-k count/duplicates")
        check(all(h["knowledge_id"] == kid and h["comprehensive_score"] > threshold
                  and h["is_active"] for h in hits), "Hit scope, threshold or activity")
        self.raw = hits
        ranked = sorted(hits, key=lambda h: -h["comprehensive_score"])
        if hits != ranked:
            ordered_tail = hits[1:] == sorted(hits[1:], key=lambda h: -h["comprehensive_score"])
            if mode == "blend" and n <= 20 and ordered_tail:
                meta = self.api("GET", self.path(kid, "").rstrip("/"))["meta"]
                if verified_leader(query, hits[0], meta.get("retrieval_aliases_v1") or []):
                    return hits
            self.issues.append("unordered_hit_test")
        return hits

    def matrix(self, kid, group):
        questions = json.loads((CORPUS / "answers.json").read_text(encoding="utf-8-sig"))
        positives = [q for q in questions if q["kind"] != "negative"]
        negative, = [q for q in questions if q["kind"] == "negative"]
        for mode in ("embedding", "blend", "keywords"):
            if group not in ("all", mode):
                continue
            threshold = 0 if mode == "keywords" else 0.1
            source = top1 = top3 = 0
            rows = []
            initial = len(self.issues)
            raw_ranks = []
            for index, item in enumerate(positives, 1):
                hits = self.hit(kid, item["query"], mode, 3, threshold)
                rank = next((i for i, h in enumerate(hits, 1) if facts(item, h)), None)
                raw_ranks.append(next((i for i, h in enumerate(self.raw, 1) if facts(item, h)), None))
                source += any(h["document_name"] == item["file"] for h in hits)
                top1 += rank == 1
                top3 += bool(rank)
                rows.append([index, item["kind"], rank, [
                    [h["document_name"], h["position"], round(h["comprehensive_score"], 4)] for h in hits
                ]])
            neg = self.hit(kid, negative["query"], mode, 3, threshold)
            emit("RECALL", {"mode": mode, "threshold": threshold, "positive": len(positives),
                            "raw_ranks": raw_ranks, "unordered_including_negative": len(self.issues) - initial,
                            "source@3": source, "fact@1": top1, "fact@3": top3, "cases": rows,
                            "negative_scores": [round(h["comprehensive_score"], 4) for h in neg]})
        if group not in ("all", "threshold"):
            return
        calibrated = [self.hit(kid, item["query"], "embedding", 3, 0.5) for item in questions]
        emit("SAMPLE_THRESHOLD", {"threshold": 0.5, "top": 3, "cases": [
            [i, next((j for j, h in enumerate(hits, 1) if facts(item, h)), None), len(hits)]
            for i, (item, hits) in enumerate(zip(questions, calibrated), 1)
        ]})
        default_hits = [self.hit(kid, item["query"], "embedding", 5, 0.6) for item in questions]
        emit("UI_DEFAULT", {"threshold": 0.6, "top": 5, "cases": [
            [i, next((j for j, h in enumerate(hits, 1) if facts(item, h)), None), len(hits)]
            for i, (item, hits) in enumerate(zip(questions, default_hits), 1)
        ]})
        blend = self.hit(kid, negative["query"], "blend", 3, 0.6)
        emit("BLEND_NEGATIVE", {"threshold": 0.6, "hits": len(blend)})
        blocked = self.hit(kid, negative["query"], "embedding", 3, 0.85)
        emit("NEGATIVE", {"threshold": 0.85, "hits": len(blocked)})
        check(not blocked, "Unexpected high-confidence negative")
        emit("HIT_TIMING", {"count": len(self.samples), "first_ms": self.samples[0],
                            "median_ms": sorted(self.samples)[len(self.samples) // 2]})

    def mutate(self, files):
        kid = self.create("编辑删除核验")
        name = "voyager-encounters.md"
        repeated = files[name].decode("utf-8").replace("## 旅行者号探测土星", "## 旅行者 1 号").encode("utf-8")
        one, = self.add(kid, {name: repeated})
        two, = self.add(kid, {name: repeated})
        check(one["id"] != two["id"], "Unexpected implicit replacement")
        self.assert_index(kid, [one, two])
        prefix = self.path(kid, "document/")
        # With otherwise identical content, exclusion must remove the disabled
        # document before applying top-k, without removing its sibling.
        second = prefix + uuid(two["id"])
        probe = one["paragraphs"][0]["content"]
        self.api("PUT", second, json={"is_active": False})
        check(not self.api("GET", second)["is_active"], "Document disable did not persist")
        active = self.hit(kid, probe, "embedding", 2, 0.98)
        check([h["document_id"] for h in active] == [one["id"]], "Inactive duplicate returned")
        self.api("PUT", second, json={"is_active": True})
        check({h["document_id"] for h in self.hit(kid, probe, "embedding", 2, 0.98)}
              == {one["id"], two["id"]}, "Enabled duplicate not restored")
        emit("DOCUMENT_FILTER", "Two matching documents -> one enabled -> both enabled")
        self.api("DELETE", second)
        self.assert_index(kid, [one])
        check(self.api("GET", prefix + uuid(one["id"]) + "/download_source_file", raw=True) == repeated,
              "Duplicate delete broke retained source")
        emit("REPEATED", "Two explicit uploads allowed; second deleted; first download intact")
        row = one["paragraphs"][0]
        pid, did = uuid(row["id"]), uuid(one["id"])
        path = prefix + did + "/paragraph/" + pid
        raw = row["content"]
        updated = sections(files["si-prefixes.md"])[0][1]

        def vector_keys():
            return sorted(v["fp"] for v in self.snapshot(kid)["vectors"] if v["paragraph_id"] == pid)

        def indexed(content):
            return any(h["id"] == pid for h in self.hit(kid, content, "embedding", 3, 0.98))

        before = vector_keys()
        check(before and indexed(raw), "Original vector does not match its exact content")
        self.api("PUT", path, json={"title": "SI", "content": updated})
        check(self.api("GET", path)["content"] == updated, "Paragraph edit did not persist")
        after = vector_keys()
        # A short text ending in a URL can be stored as two vectors, so a
        # whole-paragraph score need not equal either exact chunk score.
        chunks = next(p["chunks"] for p in self.snapshot(kid)["rows"] if p["id"] == pid)
        check(after and after != before and chunks and all(indexed(c) for c in chunks) and not indexed(raw),
              "Edit left stale embedding")
        if not any(h["id"] == pid for h in self.hit(kid, "quecto", "keywords", 3, 0.0)):
            self.issues.append("edited_term_not_retrievable")
        self.api("PUT", path, json={"is_active": False})
        check(not indexed(chunks[0]), "Inactive paragraph returned")
        self.api("PUT", path, json={"is_active": True})
        check(indexed(chunks[0]), "Re-enabled paragraph not searchable")
        emit("EDIT", "Content-only re-embedding, invalidation, disable and re-enable verified")

        self.api("PUT", path, json={"title": row["title"], "content": raw, "is_active": True})
        check(self.api("GET", path)["content"] == raw, "Combined edit did not persist")
        current = vector_keys()
        old_hit, new_hit = indexed(chunks[0]), indexed(raw)
        emit("COMBINED_EDIT", {"retained_old_vector": current == after, "old_hit": old_hit, "new_hit": new_hit})
        if self.hit(kid, "quecto", "keywords", 3, 0.0):
            self.issues.append("stale_combined_keyword")
        if old_hit or not new_hit or current == after:
            self.issues.append("stale_combined_edit")

        self.api("DELETE", path)
        check(not vector_keys() and not indexed(raw) and not indexed(chunks[0]), "Paragraph delete left results")
        doc_path = prefix + did
        self.api("DELETE", doc_path)
        final = self.snapshot(kid)
        check(not final["docs"] and not final["vectors"] and not final["rows"] and not final["sources"],
              "Document deletion left stale data")
        linked = self.read(f"SELECT count(*) FROM file WHERE source_id IN ('{did}','{uuid(two['id'])}')")
        check(linked == 0 and not self.hit(kid, raw), "Source or hit remained after deletion")
        emit("DELETE", "0 rows, 0 embeddings, 0 source/linked files, 0 hits in scratch KB")
        self.api("DELETE", PATH + "/" + kid)
        check(not self.read(f"SELECT count(*) FROM knowledge WHERE id='{kid}'"), "Scratch KB persists")
        self.created.remove(kid)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--model", default=LOCAL_MODEL, choices=(LOCAL_MODEL,))
    parser.add_argument("--only", choices=("all", "corpus", "mutation"), default="all")
    existing = parser.add_mutually_exclusive_group()
    existing.add_argument("--resume-empty", help="Only an empty QA KB left after a failed creation callback")
    existing.add_argument("--recheck", help="Check an already uploaded QA corpus, without changing it")
    parser.add_argument("--index-only", action="store_true", help="Leave the retrieval window to downstream QA")
    parser.add_argument("--matrix", choices=("all", "embedding", "blend", "keywords", "threshold"), default="all")
    args = parser.parse_args()
    if args.index_only and args.only != "corpus":
        parser.error("--index-only requires --only corpus")
    if (args.recheck or args.resume_empty) and args.only != "corpus":
        parser.error("An existing QA KB requires --only corpus")
    run = Run(args)
    files = {name: (CORPUS / "documents" / name).read_bytes() for name in PUBLIC_FILES}
    emit("INPUT_HASH", {n: hashlib.sha256(raw).hexdigest() for n, raw in files.items()})
    run.login()
    try:
        if args.only != "mutation":
            if args.recheck:
                kid = run.resume(args.recheck, recheck=True)
                docs = run.verify_saved(kid, files)
            else:
                kid = run.resume(args.resume_empty) if args.resume_empty else run.create("公共事实核验")
                docs = run.add(kid, files)
            run.assert_index(kid, docs)
            if not args.index_only:
                run.matrix(kid, args.matrix)
        if args.only != "corpus":
            run.mutate(files)
    finally:
        run.session.close()
    emit("ISSUES", {issue: run.issues.count(issue) for issue in set(run.issues)})
    check(not run.issues, "Regression checks failed; see ISSUE counts above")


if __name__ == "__main__":
    main()
