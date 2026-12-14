"""Re-run the previously exposed NOAA cases only after the isolated operator approves.

This is a regression, never a new holdout or an upgrade of the original score.
Use the same parser-owned temporary KB and its one existing model-free app.
No re-import, settings change or model binding; only new synthetic test turns.
"""
import argparse
from unittest.mock import patch

import verify_unseen_rag as original

from verify_public_rag import LOCAL_MODEL, PATH, Run, check, emit, uuid
from verify_rag_application import ADMIN_APPS, REFUSAL
from verify_rag_workflow import App
from verify_unseen_rag import dataset, login, measure


def replay(args):
    files, aliases, truth = dataset()
    run = Run(args)
    app = None
    try:
        login(run)
        owner = uuid(run.api("GET", "user/profile")["id"])
        # Restrict the read to this harness's own *paired* synthetic app and KB.
        matches = run.read(f"""
            SELECT coalesce(json_agg(row_to_json(r)), '[]'::json) FROM (
                SELECT k.id AS kid, a.id AS aid, a.name AS app_name
                FROM knowledge k
                JOIN application_knowledge_mapping link ON link.knowledge_id=k.id
                JOIN application a ON a.id=link.application_id
                JOIN model m ON k.embedding_model_id=m.id
                WHERE k.user_id='{owner}' AND a.user_id='{owner}'
                  AND k.workspace_id='default' AND a.workspace_id='default'
                  AND k.name ~ '^Kline QA holdout lake [0-9a-f]{{8}}$'
                  AND k."desc"='Public facts only: NASA scans / NOAA Great Lakes, disposable holdout'
                  AND a.name ~ '^Kline QA holdout [0-9a-f]{{10}}$'
                  AND a."desc"='NOAA independent holdout, no generation'
                  AND m.id='{uuid(LOCAL_MODEL)}' AND m.provider='model_local_provider'
                  AND a.model_id IS NULL AND a.is_publish AND NOT a.problem_optimization
                  AND a.type='SIMPLE' AND a.dialogue_number=0
                  AND (SELECT count(*) FROM application_version v WHERE v.application_id=a.id)=1
                  AND EXISTS (SELECT 1 FROM application_version v
                              WHERE v.application_id=a.id AND v.model_id IS NULL AND NOT v.problem_optimization)
            ) r
        """)
        check(len(matches) == 1, "Expected exactly one pre-existing parser-owned NOAA test pair")
        pair, = matches
        kid = uuid(pair["kid"])
        kb = run.api("GET", f"{PATH}/{kid}")
        check(kb["embedding_model_id"] == LOCAL_MODEL and kb["document_count"] == 4
              and kb["meta"]["retrieval_aliases_v1"] == aliases
              and kb["meta"]["retrieval_compound_v1"] is True, "Not the frozen enabled corpus")
        app = App(run.session, f"http://127.0.0.1:{args.port}", "regression")
        app.app_id = uuid(pair["aid"])
        app.path = ADMIN_APPS + "/" + app.app_id
        app.name = pair["app_name"]
        state = app.data("GET", app.path)
        check(not state["model"] and state["knowledge_id_list"] == [kid] and state["is_publish"]
              and not state["problem_optimization"] and state["knowledge_setting"] == {
                  "search_mode": "blend", "top_n": 3, "similarity": 0.1, "max_paragraph_char_number": 3000,
                  "evidence_policy": "anchored",
                  "no_references_setting": {"status": "designated_answer", "value": REFUSAL},
              }, "Published test configuration changed")
        run.created.add(kid)
        docs = run.verify_saved(kid, files)
        before = run.assert_index(kid, docs)
        app.reader_login()
        # The former A7, a stored partial case and a new unsupported extra
        # request (not a mere formatting suffix). Do not change the frozen set.
        subset = [c for c in original.CASES if c[0] in ("A7", "P2")]
        subset.append(("X1", "请比较苏必利尔湖与密歇根湖的平均深度，另外给出两湖的透明度。", ("S1", "M1")))
        check(len(subset) == 3, "Regression selection mismatch")
        with patch.object(original, "CASES", tuple(subset)):
            scores = measure(run, kid, truth, app, True)
        check(before["vectors"] == run.snapshot(kid)["vectors"], "Vectors changed during regression")
        emit("REGRESSION_ONLY", {"existing_app": True, "existing_kb": True, "generator": False,
                                 "unchanged_vectors": True, "calls": len(run.samples), "unsorted": len(run.issues)})
        return (not run.issues and scores["embedding_both"] == scores["blend_both"] == scores["mapped_both"] == 1
                and scores["partial_refused"] == scores["negative_refused"] == 1)
    finally:
        if app:
            app.reader.close()
        run.session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.set_defaults(model=LOCAL_MODEL)
    raise SystemExit(0 if replay(parser.parse_args()) else 1)
