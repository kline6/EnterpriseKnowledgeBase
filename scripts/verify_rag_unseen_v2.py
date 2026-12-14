"""A new unseen metric comparison set OR a separate prior-set regression.

Offline by default. Live mode is ONLY for a fresh kline-ragqa-* loopback instance
with the operator-assigned parser identity. No real model responses are requested.
"""
import argparse
import hashlib
import json
from collections import Counter
from unittest.mock import patch

import verify_unseen_rag as qa
from verify_public_rag import LOCAL_MODEL, PATH, Run, check, emit, sections, uuid
from verify_rag_application import REFUSAL
from verify_rag_workflow import App

SOURCE = "https://nssdc.gsfc.nasa.gov/planetary/factsheet/"
PLANETS = {
    "V": ("金星", "Venus", ("12104 公里", "5243 千克每立方米", "224.7 天", "35.0 千米每秒")),
    "E": ("地球", "Earth", ("12756 公里", "5514 千克每立方米", "365.2 天", "29.8 千米每秒")),
    "J": ("木星", "Jupiter", ("142984 公里", "1326 千克每立方米", "4331 天", "13.1 千米每秒")),
    "S": ("土星", "Saturn", ("120536 公里", "687 千克每立方米", "10747 天", "9.7 千米每秒")),
}
FIELDS = (
    ("赤道直径", "equatorial diameter"),
    ("平均密度", "mean density"),
    ("公转周期", "orbital period"),
    ("轨道速度", "orbital velocity"),
)
# Labels are external to all uploaded documents and never included in a question.
UNSEEN = (
    ("A1", "请比较地球与金星的赤道直径，分别给出数值。", ("E0", "V0")),
    ("A2", "土星和木星的轨道速度分别是多少？", ("S3", "J3")),
    ("A3", "地球的平均密度和公转周期分别是多少？", ("E1", "E2")),
    ("A4", "木星的赤道直径是多少，金星的公转周期是多少？", ("J0", "V2")),
    ("A5", "请比较 Jupiter 与 Saturn 的平均密度，分别给出数值。", ("J1", "S1")),
    ("A6", "地球和木星的公转周期各是多少天？", ("E2", "J2")),
    ("A7", "地球和金星哪个赤道直径更大？请给出两个数值。", ("E0", "V0")),
    ("P1", "木星和水星的平均密度分别是多少？", ("J1",)),
    ("P2", "地球的公转周期和自转周期分别是多少？", ("E2",)),
    ("N1", "请比较金星与土星的极地直径，分别给出数值。", ()),
    ("N2", "请比较金星与土星的公转周期，并给出两颗行星的自转周期。", ("V2", "S2")),
    ("N3", "地球的逃逸速度和金星的自转周期分别是多少？", ()),
)


def unseen():
    files, aliases, gold = {}, [], {}
    for key, (name, latin, values) in PLANETS.items():
        filename = f"metric-{latin.lower()}.md"
        pieces = []
        for i, ((term, meaning), value) in enumerate(zip(FIELDS, values, strict=True)):
            aliases.append(dict(entity=[name, latin], topic=[term, meaning]))
            claim = f"{name}的{term}为 {value}。"
            gold[key + str(i)] = (filename, claim)
            pieces.append(f"## {name} · {term}\n\n{claim}数据采用公制行星资料表的取值。\n来源：NASA，{SOURCE}\n")
        files[filename] = "\n".join(pieces).encode()
    corpus = [(name, body) for name, data in files.items() for _, body in sections(data)]
    check(len(files) == 4 and len(corpus) == len(gold) == 16, "Dataset size")
    for name, statement in gold.values():
        check([n for n, body in corpus if statement in body] == [name], "Expected unique support")
    for absent in ("水星", "自转周期", "极地直径", "逃逸速度"):
        check(not any(absent in body for _, body in corpus), "Negative leaked into index")
    check(Counter(tag[0] for tag, _, _ in UNSEEN) == Counter(A=7, P=2, N=3), "Unexpected case count")
    for key, query, assertions in UNSEEN:
        check(all(a in gold for a in assertions) and len(assertions) == len(set(assertions)), "Unknown claim")
        check(not any(query in body for _, body in corpus), "Unexpected query text")
    raw = json.dumps(({n: v.decode() for n, v in files.items()}, aliases, UNSEEN), ensure_ascii=False)
    digest = hashlib.sha256(raw.encode()).hexdigest()
    emit("NEW_FROZEN_SHA256", digest)
    check(digest == "cde8365683c86eb2ed24e55124af8abf649d08e9b0690a621b487c572ca31e16", "Holdout changed since freeze")
    return files, aliases, gold


def new_kb(run):
    name = f"Kline QA unseen metric {run.label}"
    data = run.api("POST", PATH + "/base", json={
        "name": name, "desc": "NASA metric data - isolated evidence evaluation",
        "folder_id": "default", "embedding_model_id": run.model,
    })
    kid = uuid(data["id"])
    check(data["name"] == name and data["document_count"] == 0 and data["embedding_model_id"] == LOCAL_MODEL,
          "New empty local corpus required")
    run.created.add(kid)
    return kid


def publish(app, kid):
    search = {"search_mode": "blend", "top_n": 3, "similarity": 0.1, "max_paragraph_char_number": 3000,
              "evidence_policy": "anchored",
              "no_references_setting": {"status": "designated_answer", "value": REFUSAL}}
    app.create({"type": "SIMPLE", "desc": "New metric holdout, no generation", "dialogue_number": 0,
                "model_id": None, "knowledge_id_list": [kid], "problem_optimization": False,
                "knowledge_setting": search, "model_setting": {"prompt": "{data}\n{question}",
                                                              "no_references_prompt": REFUSAL}})
    saved = app.publish()
    check(not saved["model"] and saved["knowledge_id_list"] == [kid]
          and saved["knowledge_setting"] == search and not saved["problem_optimization"], "Unexpected QA app")
    app.reader_login(sources=True)


def old_probe(run, kid, gold, enabled):
    tag, query, expected = next(c for c in qa.CASES if c[0] == "A7")
    for mode in ("embedding", "blend"):
        for k, threshold in ((3, .1), (20, .1), (20, 0.)):
            run.hit(kid, query, mode, k, threshold)
            labels = [qa.matched(row, gold) for row in run.raw]
            def pos(term):
                if term not in labels:
                    return None
                idx = labels.index(term)
                hit = run.raw[idx]
                return [idx + 1, hit["similarity"], hit["comprehensive_score"]]
            positions = [pos(term) for term in expected]
            emit("A7_REGRESSION_DIAG", dict(query=tag, on=enabled, mode=mode, k=k,
                                          threshold=threshold, returned=len(labels), supports=positions))
            if k == 20 and all(positions):
                break


def execute(args, inputs):
    files, aliases, gold = inputs
    prior = args.suite == "regression"
    run = Run(args)
    app = None
    try:
        qa.login(run)
        count = run.read(f"""SELECT count(*) FROM model WHERE id='{uuid(run.model)}'
                             AND provider='model_local_provider'""")
        check(run.model == LOCAL_MODEL and count == 1, "Local-only provider required")
        kid = qa.own_kb(run, "lake") if prior else new_kb(run)
        docs = run.add(kid, files)
        baseline = run.assert_index(kid, docs)
        app = App(run.session, f"http://127.0.0.1:{args.port}", "holdout" if prior else "metric")
        scores = []
        for enabled in (False, True):
            qa.configure(run, kid, aliases, enabled)
            if not enabled:
                (qa.publish if prior else publish)(app, kid)
            if prior:
                scores.append(qa.measure(run, kid, gold, app, enabled))
                old_probe(run, kid, gold, enabled)
            else:
                with patch.object(qa, "SOURCE", SOURCE), patch.object(qa, "CASES", UNSEEN):
                    scores.append(qa.measure(run, kid, gold, app, enabled))
        check(baseline["vectors"] == run.snapshot(kid)["vectors"], "Corpus vectors changed")
        emit("OUTCOME", dict(suite=args.suite, calls=len(run.samples), unsorted=len(run.issues), generator=False,
                             unchanged_vectors=True, before=scores[0], after=scores[1]))
        s = scores[1]
        return (not run.issues and s["embedding_both"] == s["blend_both"] == s["mapped_both"] == 7
                and s["partial_refused"] == 2 and s["negative_refused"] == (2 if prior else 3))
    finally:
        if app:
            app.reader.close()
        run.session.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--suite", choices=("regression", "unseen"), required=True)
    cli.add_argument("--container")
    cli.add_argument("--id")
    cli.add_argument("--port", type=int)
    cli.set_defaults(model=LOCAL_MODEL)
    options = cli.parse_args()
    case_data = qa.dataset() if options.suite == "regression" else unseen()
    if any((options.container, options.id, options.port)):
        check(all((options.container, options.id, options.port)) and options.port != 14495,
              "Only the exact disposable operator-issued loopback port is supported")
        raise SystemExit(0 if execute(options, case_data) else 1)
    emit("OFFLINE", {"documents": len(case_data[0]), "unique_facts": len(case_data[2])})
