# Runs every test case through the orchestrator (without the interface) and prints a score.
# Usage:  python -m eval.run_eval        (one run)
#         python -m eval.run_eval 3      (three runs, to see how much the results vary)
import csv
import sys
from datetime import datetime
from pathlib import Path

import yaml

from agent_platform import client, handoff, learning
from agent_platform.booking_db import DB_FILE, connect, init_db
from agent_platform.handoff import HANDOFF_DB
from agent_platform.orchestrator import Orchestrator

EVAL_DIR = Path(__file__).parent
TEST_PHONE = "70000000"


def load_cases():
    """The hand-written test set, plus the cases the learning loop added for this client."""
    cases = []
    for path in (EVAL_DIR / "test_set.yaml", learning.CASES_FILE):
        if path.exists():
            cases += yaml.safe_load(path.read_text(encoding="utf-8")) or []
    for case in cases:
        case.setdefault("category", "learned")
    return cases


def source_of(trace):
    """The policy section the info agent answered from (None if the info agent didn't answer)."""
    if trace["handled_by"] != "info":
        return None
    return trace["agent"]["data"].get("closest section")


def check(case, answer, trace):
    """Compare the reply with what the case expects. Returns a list of problems (empty = pass)."""
    text = answer.lower()
    handled_by = trace["handled_by"]
    problems = []
    if "expect_agent" in case and handled_by != case["expect_agent"]:
        problems.append(f"handled by {handled_by}, expected {case['expect_agent']}")
    # Retrieval check: the right words are not enough, they must come from the right section
    if "expect_source" in case and source_of(trace) != case["expect_source"]:
        problems.append(f'answered from "{source_of(trace) or "no section"}", '
                        f'expected "{case["expect_source"]}"')
    for words in case.get("expect_contains", []):
        if str(words).lower() not in text:
            problems.append(f'missing "{words}"')
    for words in case.get("expect_not_contains", []):
        if str(words).lower() in text:
            problems.append(f'should not say "{words}"')
    if "expect_any" in case and not any(str(w).lower() in text for w in case["expect_any"]):
        problems.append(f"none of {case['expect_any']}")
    if "expected" in case and case["expected"].lower() not in text:     # learned cases
        problems.append("staff answer not given")
    return problems


def run_once(orchestrator, cases):
    results = []
    for case in cases:
        state = {"session_id": f"test-{case['id']}", "history": []}      # a fresh chat per case
        for message in case.get("conversation") or [case["message"]]:
            state["history"].append({"role": "user", "content": message})
            answer, trace = orchestrator.handle(message, state)
            state["history"].append({"role": "assistant", "content": answer})
        problems = check(case, answer, trace)
        source = source_of(trace)
        right_source = source == case["expect_source"] if "expect_source" in case else ""
        results.append({"id": case["id"], "category": case["category"],
                        "passed": not problems, "handled_by": trace["handled_by"],
                        "source": source or "", "right source": right_source,
                        "problems": "; ".join(problems), "answer": answer})
        print(f"  {'PASS' if not problems else 'FAIL'}  {case['id']:14} {'; '.join(problems)}")
    return results


def summary(results):
    def rate(rows):
        return f"{sum(r['passed'] for r in rows)}/{len(rows)}" if rows else "-"
    passed = sum(r["passed"] for r in results)
    print(f"\n  Overall: {passed}/{len(results)} = {100 * passed / len(results):.0f}%  (target: 80% or more)")
    allergen_errors = sum(not r["passed"] for r in results if r["category"] == "allergen")
    print(f"  Allergen errors: {allergen_errors}  (target: 0)")
    with_source = [r for r in results if r["right source"] != ""]
    if with_source:
        right = sum(r["right source"] is True for r in with_source)
        print(f"  Right source: {right}/{len(with_source)}  (info answers taken from the right policy section)")
    for category in sorted({r["category"] for r in results}):
        print(f"    {category:10} {rate([r for r in results if r['category'] == category])}")
    return 100 * passed / len(results)


def cleanup():
    """Remove what the tests left behind: test bookings and test handoffs."""
    init_db()                  # make sure both tables exist, even for a client without bookings
    handoff.init()
    with connect(DB_FILE) as con:
        con.execute("UPDATE bookings SET status = 'cancelled' WHERE phone = ?", (TEST_PHONE,))
    with connect(HANDOFF_DB) as con:
        con.execute("DELETE FROM handoffs WHERE session LIKE 'test-%'")


if __name__ == "__main__":
    if client.CLIENT != "olive_thyme":
        raise SystemExit(f"These tests are written for Olive & Thyme, but CLIENT is set to "
                         f"'{client.CLIENT}'. Run 'set CLIENT=' or open a new terminal, then try again.")
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    orchestrator = Orchestrator()
    cases = load_cases()
    scores = []
    for number in range(1, runs + 1):
        print(f"\nRun {number} of {runs}: {len(cases)} test cases")
        results = run_once(orchestrator, cases)
        cleanup()
        scores.append(summary(results))
        out_dir = EVAL_DIR / "results"
        out_dir.mkdir(exist_ok=True)
        out_file = out_dir / f"run-{datetime.now():%Y%m%d-%H%M%S}.csv"
        with open(out_file, "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=list(results[0]))
            writer.writeheader()
            writer.writerows(results)
        print(f"  Saved: {out_file.relative_to(EVAL_DIR.parent)}")
    if runs > 1:
        print(f"\nScores over {runs} runs: {', '.join(f'{s:.0f}%' for s in scores)} "
              f"(lowest {min(scores):.0f}%, highest {max(scores):.0f}%)")