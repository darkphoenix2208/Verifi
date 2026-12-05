# Investigation evaluation

Run the offline evaluator contract tests from the repository root:

    python -m unittest discover -s tests -p test_investigation_eval.py

With the app dependencies and providers configured, run both workflows:

    python -m evaluations.investigations --trace investigation-trace.jsonl

The twelve synthetic starter cases label the intended investigation route. The report
measures route accuracy, completion, presence of expected evidence channels and p95
elapsed time. These checks do not measure citation accuracy, fraud detection quality,
or model cost. The trace contains case identifiers, scores, timings and error classes.
Use synthetic case IDs and keep provider data out of traces.

For an outcome-quality study, add expert-reviewed evidence and dispositions to a
held-out set. Retain case-level results and document the provider and model settings
for both workflows. A timing comparison includes genuine provider variability.
