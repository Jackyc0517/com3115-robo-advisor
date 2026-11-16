# Part A — Jacky: data, EDA and backtesting

## First task (do not start by optimizing a trading strategy)
1. Ask the team to agree assets, market, currency, provider, date ranges and adjusted-price policy.
2. Write offline tests for valid prices, duplicates, missing values, zero/negative values and provider failure.
3. Implement a callable data loader in `modules/data.py`, not top-level downloads on import.
4. Add explicit metadata and local caching policy. Do not upload provider datasets until redistribution rights are checked.
5. Create EDA: normalized price plot, returns/volatility comparison and correlation heatmap. Record dates and assumptions.

## Second task: honest portfolio evaluation
1. Agree the hold-out boundary with B; optimize exclusively on earlier data.
2. Test a simple buy-and-hold portfolio using known synthetic examples before market evaluation.
3. Implement initial weights drifting with prices; agree transaction-cost treatment and the first tradable timestamp.
4. Compare to equal initial weights over the identical assets/dates and assumptions.
5. Report cumulative performance, drawdown and clearly defined annualized metrics. Explain missing data, costs and limitations.
6. Hand C stable callable functions and output schemas, not copied notebook cells.

## Course references (do not upload originals by default)
- Lesson 9 notebook: equity curves, benchmark comparison and look-ahead demonstration. Its prices are synthetic; its strategy is single-asset, not MPT.
- Session 10 notebook: chronological split and preprocessing fitted on train only. Loan classifier is not a portfolio optimizer; optional fairness cell has an index alignment bug.
- Existing finance scripts: provider download and cost/backtest concepts only; independent stock backtests do not constitute a jointly funded portfolio. Review reuse permission and attribution first.

## Acceptance
A teammate can reproduce the workflow from documented steps; ticker alignment and costs are tested; no look-ahead; errors never appear as zero prices or fabricated market returns.
