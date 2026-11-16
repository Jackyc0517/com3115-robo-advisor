# Proposed module contracts — agree before implementation

These are interface specifications, not working functions. B/C owners and all numerical defaults remain subject to team agreement.

## Shared conventions
- pandas DataFrame: ascending unique timezone-naive trading-date index, asset tickers as unique columns, finite positive prices. Normalize provider timestamps deliberately; never silently shift trading dates.
- Decide adjusted/total-return price handling and dividend treatment together. Never combine adjusted returns with additional dividend credits.
- pandas Series weights indexed by ticker, never aligned by position. Reject missing/extra tickers. Decimal fractions internally; UI formats percentages.
- Indicators must name units and annualization assumptions. Expected statistics are historical estimates, not guaranteed returns.
- Raise ValueError for invalid input; acquisition failures should be explicit. Never substitute synthetic prices or equal weights silently.

## A: modules/data.py
`load_prices(tickers, start, end)` -> validated price DataFrame.
Document end-date inclusivity, provider, currency, timezone, adjustments and missing-data policy. Preserve acquisition metadata in an explicit companion record; agree its schema before implementing persistence. No network side effects on import.

## A: modules/analytics.py
`analyze_prices(prices)` -> documented analysis output for C. Agree exact return fields first.

## B: modules/risk.py
`score_risk(answers)` -> risk-profile record. B/C jointly define question IDs, validation, scoring, constraints and record fields.

## B: modules/optimizer.py
`optimize_portfolio(estimation_prices, risk_profile)` -> record with `weights` (ticker-indexed Series), `expected_return_annual`, `volatility_annual`, and documented solver/estimation metadata. If no feasible solution, raise an explicit error. Annualization, constraints and objective must be agreed and recorded.

## A: modules/backtest.py
`run_backtest(test_prices, weights, settings)` -> record with date-indexed `equity_curve`, `portfolio_returns`, `metrics`, and `assumptions`.
Initial proposal: one allocation estimated before the hold-out period, followed by buy-and-hold. Weights must drift with prices; a daily weighted-return dot product with fixed weights implicitly assumes daily rebalancing. Define the initial execution boundary, initial costs, cash, units/fractional shares, dividends and liquidation assumptions explicitly. Add periodic rebalancing only after a correct baseline works.
Benchmark uses identical test assets/dates, equal initial weights and the same execution/cost/rebalancing assumptions.
C must not pass the full history to the optimizer for a claimed out-of-sample test. Define and test split boundaries before integration.

## C: app.py
Collect answers, call modules, display estimates/results/dates/limitations and actionable errors. No hidden demo fallback. Demonstration fixtures must be labeled and segregated from real-data mode.

## Test approach
Agree schema tests first, then implement. Offline tests use small clearly synthetic fixtures with known expected outcomes; live-provider smoke tests are separate and cannot establish financial validity.
