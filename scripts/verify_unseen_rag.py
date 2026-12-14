"""Independent NOAA multi-fact holdout. Default execution is entirely offline.

Live mode requires assignment of a fresh kline-ragqa-* container on loopback,
its exact ID, and parser.json. No preexisting data, generator, or outside service.
The owner of the disposable instance retires all synthetic test state afterwards.
"""
import argparse
import base64
import hashlib
import json
from collections import Counter

from Crypto.Cipher import PKCS1_v1_5
from Crypto.PublicKey import RSA

from verify_public_rag import LOCAL_MODEL, PATH, Run, check, docker, emit, sections, uuid
from verify_rag_application import REFUSAL
from verify_rag_workflow import App

# First four columns of the historical low-water-depth and retention rows.
# The values are a transcription of facts; the Chinese descriptions are ours.
SOURCE = "https://apps.glerl.noaa.gov/coastwatch/webdata/statistic/physical.html"
LAKES = {
    "S": ("苏必利尔湖", "Lake Superior", ("406 米", "147 米", "191 年")),
    "M": ("密歇根湖", "Lake Michigan", ("282 米", "85 米", "99 年")),
    "H": ("休伦湖", "Lake Huron", ("229 米", "59 米", "22 年")),
    "E": ("伊利湖", "Lake Erie", ("64 米", "19 米", "2.6 年")),
}
TOPICS = (
    ("最大深度", "maximum depth"),
    ("平均深度", "average depth"),
    ("湖水停留时间", "retention time"),
)
# Only these queries (not the answer labels) enter hit_test and chat. There is
# no fifth lake, transparency or lake-island count in the uploaded documents.
CASES = (
    ("A1", "苏必利尔湖和伊利湖的最大深度分别是多少？", ("S0", "E0")),
    ("A2", "休伦湖的平均深度和湖水停留时间分别是多少？", ("H1", "H2")),
    ("A3", "密歇根湖的最大深度是多少，伊利湖的湖水停留时间是多少？", ("M0", "E2")),
    ("A4", "伊利湖的最大深度和平均深度各是多少？", ("E0", "E1")),
    ("A5", "密歇根湖和休伦湖的湖水停留时间分别是多少？", ("M2", "H2")),
    ("A6", "Lake Huron 的最大深度是多少，Lake Superior 的平均深度是多少？", ("H0", "S1")),
    ("A7", "请比较苏必利尔湖与密歇根湖的平均深度，分别给出数值。", ("S1", "M1")),
    ("P1", "伊利湖和安大略湖的平均深度分别是多少？", ("E1",)),
    ("P2", "苏必利尔湖的最大深度和湖水透明度分别是多少？", ("S0",)),
    ("N1", "休伦湖和伊利湖分别有多少座岛屿？", ()),
    ("N2", "贝加尔湖和维多利亚湖的最大深度分别是多少？", ()),
)


def dataset():
    files, aliases, truth = {}, [], {}
    for code, (cn, en, values) in LAKES.items():
        name = en.lower().replace(" ", "-") + ".md"
        pieces = []
        for i, ((kind, english), value) in enumerate(zip(TOPICS, values, strict=True)):
            aliases.append(dict(entity=[cn, en], topic=[kind, english]))
            context = "水深按低水位基准测量。" if i < 2 else "这一指标以年为单位。"
            statement = f"{cn}的{kind}为 {value}。"
            pieces.append(f"## {cn} · {kind}\n\n{statement}{context}\n来源：NOAA GLERL，{SOURCE}\n")
            truth[code + str(i)] = (name, statement)
        files[name] = "\n".join(pieces).encode()
    # Gold support must resolve to one unique paragraph in the entire corpus.
    corpus = [(name, body) for name, data in files.items() for _, body in sections(data)]
    check(len(files) == 4 and len(corpus) == len(truth) == 12, "Unexpected corpus revision")
    for name, statement in truth.values():
        check([n for n, text in corpus if statement in text] == [name], "Ambiguous gold support")
    check(Counter(c[0][0] for c in CASES) == Counter(A=7, P=2, N=2), "Holdout balance")
    for key, query, targets in CASES:
        check(len(set(targets)) == len(targets) == {"A": 2, "P": 1, "N": 0}[key[0]], "Support count")
        check(all(t in truth for t in targets) and not any(query in t for _, t in corpus), "Leaked query")
    for missing in ("安大略湖", "湖水透明度", "岛屿", "贝加尔湖", "维多利亚湖"):
        check(not any(missing in text for _, text in corpus), "Unsupported concept found")
    freeze = json.dumps(({n: b.decode() for n, b in files.items()}, aliases, CASES), ensure_ascii=False)
    digest = hashlib.sha256(freeze.encode()).hexdigest()
    check(digest == "a585e5785669093ce79e3dccfe5e9be21f380f2a40b596be7f180de749ed1ed8",
          "Holdout revision changed; do not compare with the frozen baseline")
    emit("FROZEN_SHA256", digest)
    return files, aliases, truth


def login(run):
    # Use only this operator-assigned ephemeral identity. Never log its fields.
    account = json.loads(docker("exec", run.cid, "cat", "/run/qa-only/parser.json"))
    form = {key: account[key] for key in ("username", "password")}
    public = RSA.import_key(run.api("GET", "profile")["rsa"])
    payload = PKCS1_v1_5.new(public).encrypt(json.dumps({**form, "captcha": ""}).encode())
    result = run.api("POST", "user/login", json={
        "username": form["username"], "encryptedData": base64.b64encode(payload).decode(),
    })
    run.session.headers["Authorization"] = "Bearer " + result["token"]


def own_kb(run, scope):
    check(scope in {"scan", "lake"}, "Dedicated QA data only")
    model = run.read(f"""SELECT count(*) FROM model WHERE id='{uuid(run.model)}'
                         AND provider='model_local_provider'""")
    check(model == 1 and run.model == LOCAL_MODEL, "Local embedding model required")
    name = f"Kline QA holdout {scope} {run.label}"
    data = run.api("POST", PATH + "/base", json={
        "name": name, "desc": "Public facts only: NASA scans / NOAA Great Lakes, disposable holdout",
        "folder_id": "default", "embedding_model_id": run.model,
    })
    kid = uuid(data["id"])
    check(data["name"] == name and data["document_count"] == 0, "New empty KB required")
    check(data["embedding_model_id"] == run.model, "Unexpected model")
    run.created.add(kid)
    return kid


def matched(item, truth):
    return next((key for key, (file, statement) in truth.items()
                 if item["document_name"] == file and statement in item["content"] and SOURCE in item["content"]), None)


def configure(run, kid, aliases, enabled):
    path = run.path(kid, "").rstrip("/")
    before = run.api("GET", path)["meta"]
    if enabled:
        check(before["retrieval_aliases_v1"] == aliases and before["retrieval_compound_v1"] is False,
              "Baseline changed")
    meta = {**before, "retrieval_aliases_v1": aliases, "retrieval_compound_v1": enabled}
    run.api("PUT", path, json={"meta": meta})
    check(run.api("GET", path)["meta"] == meta, "Unexpected configuration")


def publish(app, kid):
    search = {"search_mode": "blend", "top_n": 3, "similarity": 0.1, "max_paragraph_char_number": 3000,
              "evidence_policy": "anchored",
              "no_references_setting": {"status": "designated_answer", "value": REFUSAL}}
    app.create({"type": "SIMPLE", "desc": "NOAA independent holdout, no generation", "dialogue_number": 0,
                "model_id": None, "knowledge_id_list": [kid], "problem_optimization": False,
                "knowledge_setting": search, "model_setting": {"prompt": "{data}\n{question}",
                                                              "no_references_prompt": REFUSAL}})
    saved = app.publish()
    check(not saved["model"] and saved["knowledge_id_list"] == [kid]
          and saved["knowledge_setting"] == search and not saved["problem_optimization"], "Invalid QA app")
    app.reader_login(sources=True)


def measure(run, kid, truth, app, enabled):
    scores = Counter()
    for i, (key, question, expected) in enumerate(CASES):
        ranks = {}
        for mode in ("embedding", "blend"):
            run.hit(kid, question, mode, 3, 0.1)
            # Always grade the actual response order, never a re-sorted substitute.
            raw = run.raw
            labels = [matched(row, truth) for row in raw]
            check(all(labels), "Unexpected document, source or missing fact")
            rank = [labels.index(t) + 1 if t in labels else None for t in expected]
            ranks[mode] = rank
            if key.startswith("A"):
                scores[mode + "_both"] += int(all(rank))
                scores[mode + "_support"] += sum(bool(n) for n in rank)
            elif key.startswith("P"):
                scores[mode + "_known"] += int(bool(rank[0]))
            else:
                scores[mode + "_negative_hits"] += len(labels)
        stream = bool(i % 2)
        summary, row, answer = app.ask(question, stream=stream, label=key)
        steps = {s["step_type"]: s for s in row["execution_details"]}
        search, chat = steps["search_step"], steps["chat_step"]
        trace = search["evidence_filter"]
        kept = row["paragraph_list"]
        check(trace["policy"] == "anchored" and trace["kept"] == len(kept) and search["paragraph_list"] == kept
              and chat["model_id"] in (None, "None") and row["message_tokens"] == row["answer_tokens"] == 0
              and summary["persisted"] and (not stream or summary["terminal"]), "Model or saved trace mismatch")
        prompt = chat["message_list"][-2]["content"]
        for p in kept:
            check(p["knowledge_id"] == kid and any(uuid(h["id"]) == uuid(p["id"])
                  and uuid(h["document_id"]) == uuid(p["document_id"]) and p["content"] == h["content"] for h in raw),
                  "Different source in retained trace")
        labels = [matched(p, truth) for p in kept]
        coverage = trace.get("coverage") or {}
        positions = coverage.get("source_positions") or []
        mapped = (len(positions) == 2 and all(isinstance(j, int) and 1 <= j <= len(kept) for j in positions)
                  and [labels[j - 1] for j in positions] == list(expected))
        if key.startswith("A"):
            grounded = (len(kept) == 2 and set(labels) == set(expected) and answer != REFUSAL
                        and all(f"<data>{p['title']}:{p['content']}</data>" in prompt for p in kept))
            ok = (grounded and mapped and coverage.get("state") == "complete"
                  and coverage.get("required") == coverage.get("matched") == 2)
            scores["retained_both"] += int(grounded)
            scores["mapped_both"] += int(ok)
        else:
            ok = (answer == REFUSAL and not kept and not positions
                  and trace["decision"] == ("insufficient_evidence" if raw else "no_candidates")
                  and "<data>" not in prompt)
            scores["partial_refused" if key.startswith("P") else "negative_refused"] += int(ok)
        scores["turns"] += 1
        scores["terminal"] += int(stream)
        emit("PAIR", {"on": enabled, "id": key, "ranks": ranks, "retained": labels, "positions": positions,
                      "matched": coverage.get("matched"), "refused": answer == REFUSAL, "pass": ok})
    emit("SCORE", {"on": enabled, **scores})
    return scores


def live(args, inputs):
    files, aliases, truth = inputs
    run = Run(args)
    try:
        login(run)
        kid = own_kb(run, "lake")
        docs = run.add(kid, files)
        baseline = run.assert_index(kid, docs)
        app = App(run.session, f"http://127.0.0.1:{args.port}", "holdout")
        try:
            configure(run, kid, aliases, False)
            publish(app, kid)
            before = measure(run, kid, truth, app, False)
            configure(run, kid, aliases, True)
            after = measure(run, kid, truth, app, True)
        finally:
            app.reader.close()
        check(baseline["vectors"] == run.snapshot(kid)["vectors"], "Vectors changed between arms")
        emit("PAIRED", {"unchanged_vectors": True, "generator": False, "hit_calls": len(run.samples),
                        "unsorted": len(run.issues), "before": dict(before), "after": dict(after)})
        return (not run.issues and after["embedding_both"] == after["blend_both"] == after["mapped_both"] == 7
                and after["partial_refused"] == after["negative_refused"] == 2)
    finally:
        run.session.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--container")
    cli.add_argument("--id")
    cli.add_argument("--port", type=int)
    cli.set_defaults(model=LOCAL_MODEL)
    options = cli.parse_args()
    data = dataset()
    if any((options.container, options.id, options.port)):
        check(all((options.container, options.id, options.port)), "Pin the assigned loopback fixture")
        raise SystemExit(0 if live(options, data) else 1)
    emit("OFFLINE", {"documents": len(data[0]), "unique_facts": len(data[2]), "questions": len(CASES)})
