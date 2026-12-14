"""Top3 vs raw depth on a fresh, owner-scoped public QA library. No generation.

The data is a compact bilingual paraphrase of public UNESCO listing years. Neither
the scoring cases nor the bilingual rule table are uploaded as source documents.
"""

import argparse
import hashlib
import json
import re
from statistics import median

from verify_public_rag import CORPUS, LOCAL_MODEL, PATH, Run, check, emit, uuid


FILE = "heritage-depth.md"
CASES = [
    ("龙门石窟", "黄山", "Mount Huangshan", 2000, 1990),
    ("福建土楼", "泰山", "Mount Taishan", 2008, 1987),
    ("长城", "大足石刻", "Dazu Rock Carvings", 1987, 1999),
    ("武夷山", "丽江古城", "Old Town of Lijiang", 1999, 1997),
]
STABLE = [
    "福建土楼的注册年份是哪一年？",
    "请比较长城与金字塔的注册年份，分别给出数值。",
    "请比较长城与大足石刻的门票价格，分别给出数值。",
    "请比较福建土楼与泰山的注册年份，另外门票价格是多少？",
]


def public_settings(enabled):
    aliases = []
    for original, alt, canonical, _, _ in CASES:
        aliases.extend([{"entity": [original], "topic": ["注册年份"]},
                        {"entity": [canonical, alt], "topic": ["注册年份"]}])
    return {"retrieval_aliases_v1": aliases, "retrieval_compound_v1": enabled}


def question(case):
    return f"请比较{case[0]}与{case[1]}的注册年份，分别给出数值。"


def evidence(hits, case):
    result = []
    for term, year in ((case[0], case[3]), (case[2], case[4])):
        item = next(((i, round(h["comprehensive_score"], 6)) for i, h in enumerate(hits, 1)
                     if h["title"].strip() == term and h["document_name"] == FILE and term in h["content"]
                     and str(year) in h["content"]), None)
        result.append(item)
    return result


def rows(hits):
    return [(h["id"], h["similarity"], h["comprehensive_score"]) for h in hits]


def sample(run, kid, mode, enabled):
    results = [run.hit(kid, question(case), mode, 3, 0.1) for case in CASES]
    stable = [run.hit(kid, q, mode, 3, 0.1) for q in STABLE]
    pairs = [evidence(h, case) for h, case in zip(results, CASES)]
    stable_hash = hashlib.sha256(json.dumps([rows(h) for h in stable]).encode()).hexdigest()
    emit("SAMPLE", {"enabled": enabled, "mode": mode, "pairs": pairs, "stable": stable_hash,
                    "complete": sum(all(p) for p in pairs),
                    "negative_count": [len(h) for h in stable[1:]]})
    return results, [rows(h) for h in stable]


def open_own(run, key):
    kid = uuid(key)
    kb = run.api("GET", f"{PATH}/{kid}")
    check(kb["user_id"] == run.api("GET", "user/profile")["id"] and kb["id"] == kid
          and kb["embedding_model_id"] == LOCAL_MODEL and kb["workspace_id"] == "default"
          and re.fullmatch(r"Kline RAG · 候选深度 [0-9a-f]{8}", kb["name"])
          and kb["meta"] == public_settings(True), "Not an owned depth fixture")
    run.created.add(kid)
    return kid


def benchmark(run, recheck):
    files = {FILE: (CORPUS / FILE).read_bytes()}
    if recheck:
        kid = open_own(run, recheck)
        docs = run.verify_saved(kid, files)
    else:
        kid = run.create("候选深度")
        docs = run.add(kid, files)
    base = run.assert_index(kid, docs)
    check(len(base["vectors"]) == len(base["rows"]) == 36, "Expected 36 independent short passages")
    path = run.path(kid, "").rstrip("/")
    original = run.api("GET", path)["meta"]
    expected = public_settings(True) if recheck else {}
    check(original == expected, "Unexpected KB metadata")
    disabled = {}
    try:
        for flag in (False, True):
            settings = public_settings(flag)
            run.api("PUT", path, json={"meta": settings})
            check(run.api("GET", path)["meta"] == settings, "Settings mismatch")
            for mode in ("embedding", "blend"):
                hits, stable = sample(run, kid, mode, flag)
                if not flag:
                    disabled[mode] = hits, stable
                    continue
                check(stable == disabled[mode][1], "Control or negative rank/score drift")
                for i, case in enumerate(CASES):
                    detail = run.hit(kid, question(case), mode, 40, 0.1)
                    check(set(rows(hits[i])) <= set(rows(detail)), "Unexpected score or out-of-scope paragraph")
                    check(all(evidence(detail, case)), "Full-depth oracle missing an expected fact")
                    check(all(evidence(hits[i], case)), "Enabled Top3 did not cover both expected facts")
                    emit("RAW", {"case": i + 1, "mode": mode, "size": len(detail),
                                 "pair": evidence(detail, case)})
                strict = run.hit(kid, question(CASES[0]), mode, 3, 0.9)
                emit("STRICT", {"mode": mode, "size": len(strict), "pair": evidence(strict, CASES[0])})
    finally:
        if recheck and run.api("GET", path)["meta"] != original:
            run.api("PUT", path, json={"meta": original})
            check(run.api("GET", path)["meta"] == original, "Restore failed")
    check(run.snapshot(kid)["vectors"] == base["vectors"], "Index changed")
    index_hash = hashlib.sha256(json.dumps(base["vectors"], sort_keys=True).encode()).hexdigest()
    emit("INDEX_DIGEST", index_hash)
    check(not run.issues, "Ordering changed")
    emit("RESULT", {"calls": len(run.samples), "median_ms": median(run.samples), "id": kid})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--recheck")
    args = parser.parse_args()
    args.model = LOCAL_MODEL
    run = Run(args)
    try:
        run.login()
        benchmark(run, args.recheck)
    finally:
        run.session.close()


if __name__ == "__main__":
    main()
