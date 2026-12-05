"""Compare Verifi workflows against a labeled, anonymized case set."""
import argparse
import json
import math
import statistics
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path


def load_cases(path):
    cases = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("Expected a nonempty list of investigation cases")
    ids = set()
    for case in cases:
        if not case["id"] or case["id"] in ids:
            raise ValueError("Case IDs must be nonempty and unique")
        ids.add(case["id"])
        if case["route"] not in {"fiat", "crypto", "both"}:
            raise ValueError(f"Invalid expected route for {case['id']}")
        if not case["scenario"].strip():
            raise ValueError(f"Empty scenario for {case['id']}")
    return cases


def score(result, case):
    route = result.get("route")
    verdict = result.get("final_verdict") or {}
    completed = bool(verdict.get("risk_level") and verdict.get("summary"))
    sources = {
        "fiat": bool(result.get("fiat_evidence")),
        "crypto": bool(result.get("crypto_evidence")),
    }
    expected = {"fiat", "crypto"} if case["route"] == "both" else {case["route"]}
    return {
        "complete": completed,
        "route_correct": route == case["route"],
        "expected_evidence_present": all(sources[source] for source in expected),
    }


def compare(cases, runners, emit=None):
    report = {}
    for name, run in runners.items():
        rows = []
        for case in cases:
            start = time.perf_counter()
            try:
                result = run(case["scenario"], case["id"])
                row = score(result, case)
            except Exception as error:
                # Exception messages can contain source material or provider credentials.
                row = {
                    "complete": False, "route_correct": False,
                    "expected_evidence_present": False, "error_type": type(error).__name__,
                }
            row.update(
                case_id=case["id"], duration_ms=round((time.perf_counter() - start) * 1000, 3)
            )
            rows.append(row)
            if emit:
                emit({"workflow": name, **row})
        durations = sorted(row["duration_ms"] for row in rows)
        report[name] = {
            "cases": rows,
            "complete_rate": statistics.mean(row["complete"] for row in rows),
            "route_accuracy": statistics.mean(row["route_correct"] for row in rows),
            "expected_evidence_rate": statistics.mean(
                row["expected_evidence_present"] for row in rows
            ),
            "p95_duration_ms": durations[math.ceil(0.95 * len(durations)) - 1],
        }
    return report


def baseline(scenario, transaction_id):
    """Use the app's triage, evidence and synthesis without verification or retries."""
    from langgraph_pipeline.nodes import (
        crypto_investigator_node, fiat_investigator_node, synthesizer_node, triage_node,
    )

    state = {"scenario": scenario, "transaction_id": transaction_id, "messages": []}
    state.update(triage_node(state))
    route = state.get("route")
    if route in ("fiat", "both"):
        state.update(fiat_investigator_node(state))
    if route in ("crypto", "both"):
        state.update(crypto_investigator_node(state))
    state.update(synthesizer_node(state))
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=Path(__file__).with_name("cases.json"))
    parser.add_argument("--trace", type=Path, help="Write redacted per-case JSONL")
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        from langgraph_pipeline.orchestrator import run_langgraph_investigation

        runners = {"baseline": baseline, "full": run_langgraph_investigation}
        cases = load_cases(args.cases)
        if args.trace:
            with args.trace.open("w", encoding="utf-8") as trace:
                report = compare(cases, runners, lambda row: trace.write(json.dumps(row) + "\n"))
        else:
            report = compare(cases, runners)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
