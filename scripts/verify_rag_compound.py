"""Paired same-K ablation in two NEW disposable QA libraries; no generation.

Only use the isolated kline-ragqa-* fixture with its synthetic local administrator.
No answer manifests or metadata are submitted for embedding. Retain the enabled
fixture only for the test owner to verify the downstream evidence policy.
"""

import argparse
from statistics import median

from verify_public_rag import CORPUS, LOCAL_MODEL, Run, check, emit
from verify_rag_aliases import read_json
from verify_rag_matrix import inputs

# Question, then (source filename, section number, required literal) for each fact.
LAB = "mars-labs.md"
TWINS = "mars-twins.md"
TECH = "alias-holdout.md"
HERITAGE = "heritage-comparison.md"
CASES = [
    ("好奇号是哪天发射的，着陆在哪个陨石坑？", (LAB, 1, "2011-11-26"), (LAB, 2, "Gale Crater")),
    ("MER-A 和 MER-B 在火星上分别降落在哪里？", (TWINS, 1, "Gusev Crater"), (TWINS, 3, "Meridiani Planum")),
    ("高效视频编码和通用视频编码的批准日期分别是什么？", (TECH, 3, "2015-04-29"), (TECH, 4, "2020-08-29")),
    ("吴哥窟和婆罗浮屠寺庙群分别哪年列入世界遗产？", (TECH, 1, "1992"), (TECH, 2, "1991")),
    ("HEVC 和 VVC 的批准日期各是什么？", (TECH, 3, "2015-04-29"), (TECH, 4, "2020-08-29")),
    ("旅行者二号是哪天进入星际空间的，好奇号是哪天发射的？",
     ("voyager-interstellar.md", 2, "2018-11-05"), (LAB, 1, "2011-11-26")),
    ("Compare the approval of H.265 and H.266.", (TECH, 3, "2015-04-29"), (TECH, 4, "2020-08-29")),
]
PLAIN = [
    ("泰山和丽江古城的注册年份分别是哪年？", (HERITAGE, 1, "1987"), (HERITAGE, 5, "1997")),
    ("大足石刻与黄山的条目编号分别是多少？", (HERITAGE, 8, "912"), (HERITAGE, 2, "547")),
    ("黄龙风景名胜区的注册年份是哪年，庐山国家公园的条目编号是多少？",
     (HERITAGE, 3, "1992"), (HERITAGE, 4, "778")),
    ("天坛的注册年份和条目编号分别是多少？", (HERITAGE, 7, "1998"), (HERITAGE, 7, "881")),
]
CONTROL = ["好奇号火星车着陆的陨石坑英文名是什么？", "旅行者二号是哪一天进入星际空间的？"]
NEGATIVE = ["美国黄石国家公园在哪一年正式成立？", "Compare the approval of H.265 and H.265.1.",
            "高效视频编码和通用视频编码的批准日期分别是什么，另外门票价格是多少？"]
PLAIN_CONTROL = ["大足石刻的注册年份是哪一年？"]
PLAIN_NEGATIVE = ["长城与泰山的注册年份分别是哪年？", "天坛和大足石刻的门票价格分别是多少？"]


def signature(hits):
    return [(h["id"], h["similarity"], h["comprehensive_score"]) for h in hits]


def ranks(case, hits):
    return [next((i for i, h in enumerate(hits, 1)
                  if h["document_name"] == name and h["position"] == pos and term in h["content"]), None)
            for name, pos, term in case[1:]]


def observe(run, kid, mode, cases, controls, negatives, enabled):
    rows = [run.hit(kid, case[0], mode, 3, 0.1) for case in cases]
    stable = [run.hit(kid, text, mode, 3, 0.1) for text in controls + negatives]
    check(all("alias_parts" not in h and "alias_plan" not in h and "alias_query" not in h
              for hits in rows + stable for h in hits), "Internal hints exposed")
    positions = [ranks(case, hits) for case, hits in zip(cases, rows)]
    emit("MULTI", {"mode": mode, "enabled": enabled, "ranks": positions,
                   "complete": sum(all(pair) for pair in positions),
                   "negative_candidates": [len(hits) for hits in stable[len(controls):]]})
    return rows, [signature(h) for h in stable], positions


def benchmark(run, plain):
    if plain:
        files = {HERITAGE: (CORPUS / HERITAGE).read_bytes()}
        meta = {}
        cases, control, negative = PLAIN, PLAIN_CONTROL, PLAIN_NEGATIVE
    else:
        files, _, _ = inputs()
        files[TECH] = (CORPUS / TECH).read_bytes()
        meta = read_json("compound-v1.json")
        cases, control, negative = CASES, CONTROL, NEGATIVE
    kid = run.create("无词表对照" if plain else "双事实核验")
    saved = run.add(kid, files)
    snapshot = run.assert_index(kid, saved)
    path = run.path(kid, "").rstrip("/")
    check(not run.api("GET", path)["meta"], "Not an empty QA configuration")
    before, passed = {}, True
    for enabled in (False, True):
        settings = {**meta, "retrieval_compound_v1": enabled}
        run.api("PUT", path, json={"meta": settings})
        check(run.api("GET", path)["meta"] == settings, "Compound configuration mismatch")
        for mode in ("embedding", "blend"):
            rows, stable, positions = observe(run, kid, mode, cases, control, negative, enabled)
            if not enabled:
                before[mode] = rows, stable
                continue
            base, reference = before[mode]
            check(reference == stable, "Ordinary or incomplete-question candidates changed")
            changed = []
            for i, (prior, final) in enumerate(zip(base, rows)):
                if signature(prior) == signature(final):
                    continue
                # This small fixture fits the unchanged original ANN budget.
                raw = run.hit(kid, cases[i][0], mode, 20, 0.1)
                check(len(raw) < 20 and set(signature(final)) <= set(signature(raw)),
                      "Candidate outside the original pool or altered score")
                changed.append(i + 1)
            emit("COVERAGE", {"mode": mode, "changed": changed, "stable_queries": len(stable)})
            passed = passed and all(all(pair) for pair in positions)
    check(run.snapshot(kid)["vectors"] == snapshot["vectors"], "Compound edit rewrote vectors")
    emit("READY", {"library": "literal" if plain else "mapped", "id": kid, "complete": passed})
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--part", choices=("all", "mapped", "literal"), default="all")
    args = parser.parse_args()
    args.model = LOCAL_MODEL
    run = Run(args)
    try:
        run.login()
        results = [benchmark(run, group == "literal") for group in ("mapped", "literal")
                   if args.part in ("all", group)]
        emit("RESULT", {"calls": len(run.samples), "median_ms": median(run.samples),
                        "out_of_order": len(run.issues)})
        check(not run.issues and all(results), "Missing multi-fact coverage or rank mismatch")
    finally:
        run.session.close()


if __name__ == "__main__":
    main()
