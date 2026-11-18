# Part A verification

Environment actually exercised: macOS, Python 3.13.9, pandas 2.3.3,
numpy 2.1.3, yfinance 1.2.1, matplotlib 3.10.6.

Command: `python -m pytest -q -W error`
Result: **116 passed**. `git diff --check` clean.
A separate read-only AI review found no blocking calculation or leakage issue;
this is not independent human approval or proof that all financial assumptions
are suitable for the assignment.

Real execution: `python run_part_a.py --output outputs/final_verified_run`
Retrieved at 2026-11-18T21:09:18.548389+00:00, Yahoo Finance via yfinance.
VTI, VXUS, IEF, SHY: 2766 dates, 2015-01-02 to 2025-12-31; no missing cells.
Estimation 2014 rows; reserved validation 250 rows; test 502 rows.
17 report/image files written; all five PNG files decoded successfully.

Held-out first close: 2024-01-02; last close: 2025-12-31.
Demonstration: fixed equal weights, buy-and-hold, initial capital 10000,
10 bps hypothetical entry fee, no final sale; assumed USD; risk-free rate zero.
Portfolio and benchmark match intentionally, not evidence of optimisation.

| Metric | Demonstration |
|---|---:|
| Total return | 25.77% |
| Calendar-time CAGR | 12.17% |
| Annualized sample volatility | 7.90% |
| Sharpe ratio | 1.506 |
| Maximum drawdown (positive loss) | 7.63% |

Values are rounded from actual CSV output. Later downloads may differ due to
provider revisions and adjusted-price factors. Do not treat these as a forecast.

Consolidation verification: all 116 tests pass after moving EDA into data.py
and consolidating 113 Part A cases into test_part_a.py. The other three cases
cover UI startup and pending B functions. Re-ran the live pipeline with 2766
price dates; reports saved locally under outputs/consolidated_verified_run.
The original run above is retained as a historical receipt.

Remaining: human review; confirm group assumptions and rubric; connect B's MPT
and risk profile with C's interface. app.py intentionally remains the old startup
scaffold; use the runner for Part A, not the disabled UI button.
