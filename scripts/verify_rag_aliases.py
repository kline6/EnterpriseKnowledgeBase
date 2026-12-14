"""Paired live Top3 ablation on new, isolated KBs with the same local model.

Run only against a disposable kline-ragqa-* instance. The fixture owner removes
both KBs after use. This script never changes an existing KB or a model.
"""

import argparse
import json
from statistics import median

from verify_public_rag import CORPUS, LOCAL_MODEL, Run, check, emit, facts
from verify_rag_matrix import inputs


def read_json(name):
    return json.loads((CORPUS / name).read_text(encoding="utf-8-sig"))


def configure(run, kid, aliases):
    # The authenticated PUT replaces meta. Preserve all other existing fields.
    path = run.path(kid, "").rstrip("/")
    previous = run.api("GET", path)["meta"]
    changed = {**previous, **aliases}
    check(not previous.get("retrieval_aliases_v1"), "Baseline already configured")
    run.api("PUT", path, json={"meta": changed})
    check(run.api("GET", path)["meta"] == changed, "Alias settings did not persist")


def rank(item, hits):
    return next((i for i, hit in enumerate(hits, 1) if facts(item, hit)), None)


def signature(hits):
    return [(h["id"], round(h["comprehensive_score"], 6)) for h in hits]


def probe(run, kid, positives, mode, enabled):
    case = positives[3]
    data = {}
    for name, text in (("zh", case["query"]), ("en", "When did Voyager 2 reach interstellar space?")):
        hits = run.hit(kid, text, mode, 10, 0.1)
        pos = rank(case, hits)
        data[name] = [pos, round(hits[pos-1]["comprehensive_score"], 6) if pos else None]
    strict = run.hit(kid, case["query"], mode, 3, 0.6)
    check(not rank(case, strict), "The candidate crossed its original threshold")
    if enabled and mode == "blend":
        check(not strict, "A different event replaced a missing trusted pair")
    linked = run.hit(kid, "好奇号是哪天发射的，着陆在哪个陨石坑？", mode, 5, 0.1)
    data["two_facts"] = [rank(positives[i], linked) for i in (10, 11)]
    emit("PROBE", {"mode": mode, "enabled": enabled, **data})
    return data


def measure(run, kid, group, positives, negatives, mode, enabled):
    hits = [run.hit(kid, item["query"], mode, 3, 0.1) for item in positives]
    bad = [run.hit(kid, item["query"], mode, 3, 0.1) for item in negatives]
    ranks = [rank(item, result) for item, result in zip(positives, hits)]
    check(all(not {"alias_query", "alias_match", "alias_pair", "lexical_candidate"}.intersection(h)
              for result in hits + bad for h in result),
          "An internal hint escaped through the hit-test endpoint")
    emit("TOP3", {
        "group": group, "mode": mode, "enabled": enabled, "ranks": ranks,
        "facts@1": ranks.count(1), "facts@3": sum(bool(i) for i in ranks),
        "negative_hits": [len(h) for h in bad],
        "negative_top": [round(h[0]["comprehensive_score"], 5) if h else None for h in bad],
    })
    profile = {}
    if group == "core":
        profile = probe(run, kid, positives, mode, enabled)
        if enabled:
            expected = 1 if mode == "blend" else 3
            check(ranks[3] == expected, "Unexpected CJK rescue position")
            check(signature(hits[3])[expected - 1][1] == profile["zh"][1], "CJK score inflation")
            if mode == "blend":
                single = run.hit(kid, positives[3]["query"], mode, 1, 0.1)
                check(signature(single) == signature(hits[3])[:1], "Top1 did not keep the verified leader")
        else:
            check(not ranks[3] and profile["zh"][0] == 4 and profile["en"][0] == 1,
                  "Baseline changed: inspect the public documents and local model")
    elif enabled and mode == "blend":
        check(all(pos == 1 for pos in ranks), "A held-out pair did not rank first")
    return ranks, [signature(h) for h in bad], [signature(h) for h in hits], profile


def compare(before, after, mode):
    prior, old_negatives, old_rows, original = before
    current, new_negatives, new_rows, updated = after
    check(old_negatives == new_negatives, "Negative candidates changed")
    check(all(current), "Missing evidence in Top3; inspect ANN candidate depth and scores")
    check(all(not old or (new and new <= old) for old, new in zip(prior, current)), "Positive recall regressed")
    if original:
        check(original["zh"][1] == updated["zh"][1], "Original score changed")
    for old, new, pos in zip(old_rows, new_rows, current):
        if mode == "embedding":
            check(old[:2] == new[:2], "Leading vector ranks changed")
        elif old != new:
            check(pos == 1, "Promoted a non-evidence row")
            check(new[1:] == [r for r in old if r[0] != new[0][0]][:2], "Unexpected change after the leader")
            check(all(r == new[0] for r in old if r[0] == new[0][0]), "Score changed on promotion")


def benchmark(run, group, modes):
    files, positives, negatives = inputs()
    if group == "holdout":
        files["alias-holdout.md"] = (CORPUS / "alias-holdout.md").read_bytes()
        cases = read_json("alias-holdout.json")
        positives = [item for item in cases if item["kind"] != "negative"]
        negatives = [item for item in cases if item["kind"] == "negative"]
        check(len(positives) == 6 and len(negatives) == 4, "Unexpected holdout revision")
    kid = run.create("别名对照" if group == "core" else "术语盲测")
    docs = run.add(kid, files)
    baseline = run.assert_index(kid, docs)
    before = {m: measure(run, kid, group, positives, negatives, m, False) for m in modes}
    configure(run, kid, read_json("aliases-v1.json"))
    for mode in modes:
        compare(before[mode], measure(run, kid, group, positives, negatives, mode, True), mode)
    check(baseline["vectors"] == run.snapshot(kid)["vectors"], "Alias edit rewrote vectors")
    emit("READY", {"group": group, "id": kid, "changed_vectors": 0, "changed_negatives": 0})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--part", choices=("all", "core", "holdout"), default="all")
    parser.add_argument("--mode", choices=("both", "embedding", "blend"), default="both")
    args = parser.parse_args()
    args.model = LOCAL_MODEL
    run = Run(args)
    modes = ("embedding", "blend") if args.mode == "both" else (args.mode,)
    try:
        run.login()
        for group in ("core", "holdout"):
            if args.part in ("all", group):
                benchmark(run, group, modes)
        emit("RESULT", {"calls": len(run.samples), "median_ms": median(run.samples),
                        "unsorted": len(run.issues)})
        check(not run.issues, "Unsorted response")
    finally:
        run.session.close()


if __name__ == "__main__":
    main()
