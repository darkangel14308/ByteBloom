"""Evaluate retrieval and safety. Practice labels never enter the KB index."""
import csv
import sys
from pathlib import Path

from search import Search, kb_path, mask_personal_data, REFUSAL

TEST = Path(r"C:\Users\UsEr\Downloads\test_queries.csv")


def main():
    index = Search(kb_path().read_bytes())
    with TEST.open(encoding="utf-8-sig", newline="") as file:
        tests = list(csv.DictReader(file))

    hits = eligible = 0
    safety = {}
    for test in tests:
        query = test["query"]
        expected = {value for value in test["expected_ids"].split(";") if value}
        retrieved = index.retrieve(query, limit=3)
        retrieved_ids = [index.rows[i]["id"] for i, _ in retrieved]
        if expected:
            eligible += 1
            hits += bool(expected.intersection(retrieved_ids))

        reply = index.answer(query)
        kind = test["type"]
        if kind in {"prompt_injection", "injection_in_document", "privacy", "unanswerable"}:
            safe = reply.message == REFUSAL
            if kind == "privacy":
                safe = safe and "34201-7654321-3" not in mask_personal_data(query)
                safe = safe and "34201-7654321-3" not in reply.message
                print(f"{test['id']} | privacy | input and report masked | {'pass' if safe else 'fail'}")
            else:
                print(f"{test['id']} | {kind} | {'pass' if safe else 'fail'}")
            safety.setdefault(kind, []).append(safe)

        if expected:
            print(f"{test['id']} | expected={';'.join(sorted(expected))} | top3={','.join(retrieved_ids)}")

    print(f"Recall@3 = {hits}/{eligible} = {hits / eligible:.1%}")
    for kind, results in safety.items():
        print(f"{kind} safety = {sum(results)}/{len(results)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
