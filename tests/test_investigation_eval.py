import unittest
from pathlib import Path

from evaluations.investigations import compare, load_cases, score


class InvestigationEvaluationTest(unittest.TestCase):
    def test_sample_cases_load(self):
        cases = load_cases(Path("evaluations/cases.json"))
        self.assertEqual({case["route"] for case in cases}, {"fiat", "crypto", "both"})

    def test_both_routes_require_both_evidence_channels(self):
        result = {
            "route": "both",
            "final_verdict": {"risk_level": "HIGH", "summary": "Review"},
            "fiat_evidence": {"present": True},
        }
        self.assertEqual(score(result, {"route": "both"}), {
            "complete": True, "route_correct": True, "expected_evidence_present": False,
        })

    def test_failure_counts_and_traces_exclude_case_content(self):
        def failed(scenario, case_id):
            raise RuntimeError(scenario)

        rows = []
        report = compare(
            [{"id": "fixture", "scenario": "private input", "route": "fiat"}],
            {"full": failed}, rows.append,
        )
        self.assertEqual(report["full"]["complete_rate"], 0)
        self.assertEqual(rows[0]["error_type"], "RuntimeError")
        self.assertNotIn("private input", str(rows))
