"""Small live retrieval benchmark for the isolated Docker QA fixture.

Inputs: two versioned public corpora, no provider secrets. The first three-file
run must exist and be owned by this test login. Only a NEW five-file KB is
written here. The deployment owner disposes of the fixture after review.
"""

import argparse
import json
import re
from statistics import median

from verify_public_rag import CORPUS, LOCAL_MODEL, PUBLIC_FILES, Run, check, docker, emit, facts, uuid

MARS = CORPUS.parent / "rag-layout"
MARS_FILES = ("mars-twins.md", "mars-labs.md")


def inputs():
    files = {}
    questions = []
    for base, names in [(CORPUS, PUBLIC_FILES), (MARS, MARS_FILES)]:
        files.update({n: (base / "documents" / n).read_bytes() for n in names})
        questions.extend(json.loads((base / "answers.json").read_text(encoding="utf-8-sig")))
    positives = [q for q in questions if q["kind"] != "negative"]
    negatives = [q for q in questions if q["kind"] == "negative"]
    check(len(files) == 5 and len(positives) == 14 and len(negatives) == 3, "Unexpected benchmark revision")
    return files, positives, negatives


def reopen(run, arg):
    kid = uuid(arg)
    uid = uuid(run.api("GET", "user/profile")["id"])
    name = run.read(f"""
        SELECT coalesce((SELECT to_json(name) FROM knowledge WHERE id='{kid}' AND user_id='{uid}'
          AND "desc"='NASA / NIST public facts, isolated QA' AND embedding_model_id='{run.model}'
          AND workspace_id='default'), 'null'::json)
    """)
    check(name and re.fullmatch(r"Kline RAG · 检索矩阵 [0-9a-f]{8}", name), "Not our QA matrix")
    run.created.add(kid)
    return kid


def fingerprint(run, first, second):
    check({first, second} <= run.created and first != second, "Distinct owned KBs required")
    result = run.read(f"""
        WITH probes AS (
            SELECT d.name,p.position,p.content,p.knowledge_id,e.embedding
            FROM paragraph p JOIN document d ON d.id=p.document_id
            JOIN embedding e ON e.paragraph_id=p.id AND e.knowledge_id=p.knowledge_id
            WHERE p.knowledge_id IN ('{uuid(first)}','{uuid(second)}')
              AND e.source_type='1' AND cardinality(p.chunks)=1
        )
        SELECT json_build_object(
          'matched',count(*), 'same_bytes',count(*) FILTER (WHERE a.embedding=b.embedding),
          'min_cos',min(1-(a.embedding <=> b.embedding)),
          'max_cos_dot_delta',max(abs((1-(a.embedding <=> b.embedding)) - (-(a.embedding <#> b.embedding)))),
          'fixed_sha256',max(encode(sha256(vector_send(a.embedding)),'hex'))
           FILTER (WHERE a.name='voyager-encounters.md' AND a.position=1))
        FROM probes a JOIN probes b USING (name,position,content)
        WHERE a.knowledge_id='{first}' AND b.knowledge_id='{second}'
    """)
    emit("PROBE", result)
    check(result["matched"] >= 3 and result["min_cos"] >= 0.999 and result["fixed_sha256"],
          "The two public ingests may have diverged; inspect the local embedding model")


def pg_pair(run, query, settings):
    # Keep enable_* and ef_search experiments in one read-only transaction.
    out = docker(
        "exec", run.cid, "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", "root", "-d", "kline",
        "-Atc", "BEGIN READ ONLY; SET LOCAL statement_timeout='7s'; " + settings +
        " EXPLAIN (FORMAT JSON) " + query +
        "; SELECT coalesce(json_agg(x), '[]') FROM (" + query + ") x; COMMIT;",
    )
    plan, end = json.JSONDecoder().raw_decode(out)
    return plan[0]["Plan"], json.loads(out[end:].strip())


def index_oracle(run, kid, docs, snap):
    check(kid in run.created, "Refuse external knowledge base")
    kid = uuid(kid)
    dims = int(snap["vectors"][0]["dims"])
    # Force the extension to load in this otherwise fresh psql connection.
    info = run.read(f"""
        WITH loaded AS MATERIALIZED (
            SELECT vector_dims(embedding) AS dim FROM embedding WHERE knowledge_id='{kid}' LIMIT 1
        )
        SELECT json_build_object(
          'dim', loaded.dim, 'version', (SELECT extversion FROM pg_extension WHERE extname='vector'),
          'ef_search',current_setting('hnsw.ef_search',true),
          'reloptions', (SELECT reloptions FROM pg_class WHERE relname='embedding_hnsw_idx_{kid}'))
        FROM loaded
    """)
    emit("PGVECTOR", info)
    by_name = {d["name"]: d for d in docs}
    probe = uuid(by_name["voyager-encounters.md"]["paragraphs"][0]["id"])
    filtered_doc = uuid(by_name["mars-twins.md"]["id"])
    expr = (f"embedding::vector({dims}) <=> (SELECT embedding::vector({dims}) FROM embedding "
            f"WHERE knowledge_id='{kid}' AND paragraph_id='{probe}' LIMIT 1)")
    variants = {
        "natural": "",
        "exact": "SET LOCAL enable_indexscan=off; SET LOCAL enable_bitmapscan=off;",
        "hnsw": "SET LOCAL enable_seqscan=off; SET LOCAL enable_sort=off;",
        "low_ef": ("SET LOCAL enable_seqscan=off; SET LOCAL enable_sort=off; "
                   "SET LOCAL hnsw.ef_search=1;"),
    }
    for filtered in (False, True):
        where = f"AND document_id='{filtered_doc}'" if filtered else ""
        query = (f"SELECT id,document_id,1-({expr}) AS score FROM embedding "
                 f"WHERE knowledge_id='{kid}' AND is_active {where} ORDER BY {expr} LIMIT 3")
        results = {}
        report = {}
        for label, settings in variants.items():
            plan, rows = pg_pair(run, query, settings)
            hnsw = f"embedding_hnsw_idx_{kid}" in json.dumps(plan)
            if label != "natural":
                check(hnsw == (label != "exact"), f"Did not exercise the intended {label} plan")
            check(not filtered or all(r["document_id"] == filtered_doc for r in rows), "Filter not applied")
            results[label] = [r["id"] for r in rows]
            report[label] = {"hnsw": hnsw, "scores": [round(r["score"], 5) for r in rows]}
        truth = results["exact"]
        check(len(truth) == 3, "Insufficient control rows")
        for label, ids in results.items():
            report[label]["match@3"] = len(set(truth) & set(ids))
        emit("ORACLE_FILTERED" if filtered else "ORACLE", report)


def one_mode(run, kid, positives, negatives, mode, threshold):
    fact_ranks, source_ranks, scores = [], [], []
    for item in positives:
        hits = run.hit(kid, item["query"], mode, 3, threshold)
        rank = next((i for i, h in enumerate(hits, 1) if facts(item, h)), None)
        fact_ranks.append(rank)
        source_ranks.append(next((i for i, h in enumerate(hits, 1) if h["document_name"] == item["file"]), None))
        scores.append(round(hits[rank-1]["comprehensive_score"], 4) if rank else None)
    bad = [run.hit(kid, q["query"], mode, 3, threshold) for q in negatives]
    emit("MATRIX", {
        "mode": mode, "threshold": threshold, "fact@1": fact_ranks.count(1),
        "fact@3": sum(bool(i) for i in fact_ranks), "source@3": sum(bool(i) for i in source_ranks),
        "rank": fact_ranks, "fact_score": scores, "negative_count": [len(h) for h in bad],
        "negative_top_score": [round(h[0]["comprehensive_score"], 4) if h else None for h in bad],
    })


def linked_cases(run, kid, positives):
    groups = [
        ("MER-A 和 MER-B 在火星上分别降落在哪里？", [6, 8]),
        ("好奇号是哪天发射的，着陆在哪个陨石坑？", [10, 11]),
    ]
    for mode in ("embedding", "blend", "keywords"):
        for query, positions in groups:
            hits = run.hit(kid, query, mode, 5, 0.1)
            ranks = [next((i for i, h in enumerate(hits, 1) if facts(positives[pos], h)), None)
                     for pos in positions]
            emit("TWO_FACTS", {"mode": mode, "case": positions, "fact_ranks": ranks})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--recheck")
    parser.add_argument("--part", choices=("all", "index", "matrix", "linked"), default="all")
    parser.add_argument("--mode", choices=("all", "embedding", "keywords", "blend"), default="all")
    args = parser.parse_args()
    args.model = LOCAL_MODEL
    run = Run(args)
    files, positives, negatives = inputs()
    run.login()
    try:
        base = run.resume(args.baseline, recheck=True)
        if args.recheck:
            kid = reopen(run, args.recheck)
            docs = run.verify_saved(kid, files)
        else:
            kid = run.create("检索矩阵")
            docs = run.add(kid, files)
        snap = run.assert_index(kid, docs)
        if args.part in ("all", "index"):
            fingerprint(run, base, kid)
            index_oracle(run, kid, docs, snap)
        if args.part in ("all", "matrix"):
            for mode in ("embedding", "keywords", "blend"):
                if args.mode not in (mode, "all"):
                    continue
                for threshold in (0.1, 0.5, 0.6):
                    one_mode(run, kid, positives, negatives, mode, threshold)
        if args.part in ("all", "linked"):
            linked_cases(run, kid, positives)
        if run.samples:
            emit("RETRIEVAL", {"calls": len(run.samples), "median_ms": median(run.samples),
                               "p95_ms": sorted(run.samples)[int(0.95 * (len(run.samples) - 1))],
                               "out_of_order": len(run.issues)})
        check(not run.issues, "Hit scores are not monotonic")
    finally:
        run.session.close()


if __name__ == "__main__":
    main()
