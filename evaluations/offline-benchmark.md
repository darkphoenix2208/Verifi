# Offline investigation benchmark

This is a smoke benchmark of the 12 synthetic cases in [cases.json](cases.json).
It compares the simpler workflow and the application's full investigation entry
point at commit `f9f08a9`. The local Windows run used Python 3.13, offline model
lookup and no configured hosted model credentials.

| Metric | Baseline | Full workflow |
| --- | ---: | ---: |
| Completed investigations | 12 / 12 | 12 / 12 |
| Exact triage routes | 8 / 12 | 8 / 12 |
| Expected evidence channels present | 12 / 12 | 12 / 12 |

Both workflows missed the exact route on all four crypto-only cases. The presence
check only requires that expected channels returned a nonempty value. It can pass
for an overbroad route or a channel containing fallback data, and it does not
establish evidence or citation accuracy.

To reproduce, run `python -m evaluations.investigations --trace investigation-trace.jsonl`
from the repository root. The baseline was first and paid a cold startup cost.
With 12 samples the reported p95 is the maximum. These timing values are useful
for diagnosis only. Use process-isolated warm-up, alternating workflow order,
and a larger case set for performance comparisons. This smoke benchmark did
not measure model quality, token cost, or hosted provider performance.
