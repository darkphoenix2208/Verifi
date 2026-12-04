from unittest import TestCase

from langgraph_pipeline.nodes import formatting_node, judge_node


class InvestigationReviewTest(TestCase):
    def test_unverified_claims_still_require_review_after_retries(self):
        state = {"facts_verified": False, "loop_count": 2,
                 "final_verdict": {"recommended_actions": ["Candidate action"]}}
        state.update(judge_node(state))
        self.assertEqual(state["judge_ruling"], "REJECTED")
        verdict = formatting_node(state)["final_verdict"]
        self.assertTrue(verdict["requires_human_review"])
        self.assertEqual(verdict["recommended_actions"], ["Send this investigation for human review."])

    def test_approved_report_keeps_recommendations(self):
        state = {"facts_verified": True, "loop_count": 2,
                 "final_verdict": {"recommended_actions": ["Candidate action"]}}
        state.update(judge_node(state))
        self.assertEqual(state["judge_ruling"], "APPROVED")
        verdict = formatting_node(state)["final_verdict"]
        self.assertFalse(verdict["requires_human_review"])
        self.assertEqual(verdict["recommended_actions"], ["Candidate action"])

