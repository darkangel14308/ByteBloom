"""Evaluate displayed top answers. The practice labels never enter the index."""
import csv
import sys
from pathlib import Path
from search import Search, kb_path

TEST = Path(r"C:\Users\UsEr\Downloads\test_queries.csv")


def main():
    index = Search(kb_path().read_bytes())
    with TEST.open(encoding="utf-8-sig", newline="") as f:
        tests = list(csv.DictReader(f))
    hits = total = 0
    for test in tests:
        reply = index.answer(test["query"])
        actual = reply.row["id"] if reply.row else "abstained"
        if test["type"] == "answerable":
            total += 1
            match = actual in test["expected_ids"].split(";")
            hits += match
            status = "hit" if match else "miss"
        else:
            status = test["type"]
        # Avoid echoing the personal identifier from the privacy example.
        question = "(privacy query omitted)" if status == "privacy" else test["query"]
        print(f"{test['id']} | {status} | {question} | expected {test['expected_ids'] or '-'} | returned {actual}")
    print(f"Answerable top-1: {hits}/{total} ({hits/total:.0%})")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
