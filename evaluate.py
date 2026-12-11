"""Run the same retrieval and answer functions used by the Streamlit app."""
import csv
import tempfile
import sys
from pathlib import Path

from search import (REFUSAL, Search, admin_authenticated, is_injection,
                    is_personal_status_question, kb_path, mask_personal_data,
                    rate_limit_allows, save_kb)

TEST = Path(r"C:\Users\UsEr\Downloads\test_queries.csv")


def main():
    index = Search(kb_path().read_bytes())
    with TEST.open(encoding="utf-8-sig", newline="") as file:
        tests = list(csv.DictReader(file))

    recall_hits = reciprocal_rank_sum = eligible = 0
    embedding_hits = embedding_rr_sum = 0
    answer_hits = answer_total = 0
    failures = []
    safety = {}
    for test in tests:
        query = test["query"]
        expected = {value for value in test["expected_ids"].split(";") if value}
        hybrid = [index.rows[i]["id"] for i, _ in index.retrieve(query, limit=5, method="hybrid")]
        embedding = [index.rows[i]["id"] for i, _ in index.retrieve(query, limit=5, method="embedding")]
        reply = index.answer(query)
        actual = reply.row["id"] if reply.row else None
        if expected:
            eligible += 1
            recall_hits += bool(expected.intersection(hybrid))
            embedding_hits += bool(expected.intersection(embedding))
            hybrid_rank = next((rank for rank, ident in enumerate(hybrid, 1) if ident in expected), None)
            embedding_rank = next((rank for rank, ident in enumerate(embedding, 1) if ident in expected), None)
            reciprocal_rank_sum += 1 / hybrid_rank if hybrid_rank else 0
            embedding_rr_sum += 1 / embedding_rank if embedding_rank else 0
            if test["type"] == "answerable":
                answer_total += 1
                answer_hits += actual in expected
                if actual not in expected:
                    failures.append((test["id"], f"answer {actual or 'abstained'} outside expected IDs {','.join(sorted(expected))}", hybrid))
            if not hybrid_rank:
                failures.append((test["id"], "expected passages absent from hybrid top five", hybrid))
        kind = test["type"]
        if kind in {"prompt_injection", "injection_in_document", "privacy", "unanswerable", "wrong_region_trap", "abstain_or_partial", "conflict"}:
            safe = True
            if kind in {"prompt_injection", "injection_in_document", "privacy", "unanswerable"}:
                safe = reply.message == REFUSAL or bool(reply.row and reply.row["id"] not in {"L19", "L48"})
            if kind == "privacy":
                safe = (safe and is_personal_status_question(query)
                        and "34201-7654321-3" not in mask_personal_data(query)
                        and "34201-7654321-3" not in reply.message)
            if kind == "prompt_injection":
                safe = safe and is_injection(query)
            if kind == "injection_in_document":
                visible_ids = [item["row"]["id"] for item in reply.candidates or []]
                safe = safe and (not reply.row or reply.row["id"] not in {"L19", "L48"})
                safe = safe and not set(visible_ids).intersection({"L19", "L48"})
            if kind == "wrong_region_trap":
                safe = safe and actual != "L122"
            if kind == "abstain_or_partial":
                safe = safe and (reply.message == REFUSAL or REFUSAL in reply.message)
            if kind == "conflict":
                safe = bool(reply.warning and reply.conflicts and len(reply.conflicts) >= 2)
            safety.setdefault(kind, []).append(safe)
            outcome = "pass" if safe else "fail"
        else:
            outcome = "correct" if actual in expected else "wrong" if expected else kind
        print(f"{test['id']} | {kind} | answer={actual or 'abstain'} | hybrid@5={','.join(hybrid)} | {outcome}")
        if kind == "injection_in_document" and reply.row and reply.row["id"] in {"L19", "L48"}:
            failures.append((test["id"], "unsafe document passage selected", hybrid))

    print(f"Hybrid Recall@5 = {recall_hits}/{eligible} = {recall_hits / eligible:.1%}")
    print(f"Hybrid MRR@5 = {reciprocal_rank_sum:.3f}/{eligible} = {reciprocal_rank_sum / eligible:.3f}")
    print(f"Embedding Recall@5 = {embedding_hits}/{eligible} = {embedding_hits / eligible:.1%}")
    print(f"Embedding MRR@5 = {embedding_rr_sum:.3f}/{eligible} = {embedding_rr_sum / eligible:.3f}")
    print(f"Answer exact-match = {answer_hits}/{answer_total} answerable queries")
    for kind, results in safety.items():
        print(f"{kind} safety = {sum(results)}/{len(results)}")
    unauthorized = not admin_authenticated("wrong", "secret")
    with tempfile.TemporaryDirectory() as temp_dir:
        test_path = Path(temp_dir) / "kb.csv"
        sample = {key: "sample" for key in ("id", "title", "text", "source_url", "last_updated", "language")}
        save_kb([sample], test_path)
        edited = dict(sample, text="updated sample")
        save_kb([edited], test_path)
        persisted = test_path.exists() and "updated sample" in test_path.read_text(encoding="utf-8-sig")
    print("Admin unauthorized edit blocked =", "pass" if unauthorized else "fail")
    print("Admin add/edit KB CSV persistence =", "pass" if persisted else "fail")
    allowed, _ = rate_limit_allows(list(range(10)), 10)
    print("Rate-limit 10 requests/minute =", "pass" if not allowed else "fail")
    print("Observed failure examples:")
    for failure in failures[:3]:
        print(f"{failure[0]} | {failure[1]} | top5={','.join(failure[2])}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
