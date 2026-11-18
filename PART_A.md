# Part A: data, EDA and backtesting

This is an AI-assisted implementation for team review, not a complete robo-advisor.
Risk scoring, MPT optimisation and the final UI remain separate tasks.

## Run

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q -W error
python run_part_a.py --output outputs/my_run
```

Use a new output directory to preserve old reports. Named output files are
otherwise overwritten. Network failures stop the run; no synthetic fallback is used.
Reports and market data are ignored by Git.

## Files and flow

- `data.py`: `load_prices(tickers, start, end)` downloads adjusted daily Close
  prices with an exclusive end date. `validate_prices` checks a reusable table.
  Prices are a DataFrame, date index, one ticker per column in requested order.
  Invalid/missing/nonpositive/infinite prices and duplicate dates are rejected.
  Downloads are sorted by date. Local trading dates are preserved when removing
  timezone information. Currency is assumed USD, not independently verified.
  Missing *cells* are detected; missing entire sessions need an exchange calendar.
- EDA is also in `data.py`: `summarize_prices(prices)` returns daily returns, descriptive statistics,
  Pearson correlations and extreme-return flags. `save_eda(prices, output_dir)`
  exports five CSVs, four charts and metadata. Only pass the intended estimation
  window. A 10% absolute daily return is an investigation flag, not a deletion rule.
- `backtest.py`: `run_backtest(test_prices, weights, settings)` returns portfolio
  and equal-weight benchmark curves, periodic returns, metrics and assumptions.
- `run_part_a.py`: downloadable real-data pipeline demonstration. It uses fixed
  equal weights for both portfolio and benchmark, so curves should overlap.
  It DOES NOT implement or evaluate MPT, select an allocation, or prove outperformance.
- `test_part_a.py` contains all Part A tests, using clearly identified synthetic
  fixtures offline, not market results.
- `run_part_a.py` is a temporary standalone runner; remove only after C integrates
  the workflow and its pipeline test is updated. Final Part A layout: data.py,
  backtest.py and test_part_a.py.

## Proposed periods

Configured assets: VTI, VXUS, IEF, SHY. Download 2015-01-01 to 2026-01-01 exclusive.
EDA: up to 2022-12-31. Reserve 2023 for validation. Test: 2024-01-01 to 2025-12-31.
The demonstration does not use validation or test prices to select its fixed weights.
These are proposals, not lecturer-mandated or team-approved choices.

## Backtest interface

```python
import pandas as pd
from backtest import run_backtest

# Replace with B's past-data-only optimisation output when available.
weights = pd.Series({'VTI': 0.25, 'VXUS': 0.25, 'IEF': 0.25, 'SHY': 0.25})
result = run_backtest(test_prices, weights, {
    'initial_value': 10000,
    'transaction_cost_bps': 10,
    'rebalance': 'buy_and_hold',
    'periods_per_year': 252,
    'risk_free_rate': 0,
})
```

Weights must be a labeled Series with exactly the price assets, nonnegative,
finite and summing to one (roundoff tolerance 1e-10). No shorts or leverage.
Supported modes: `buy_and_hold` and `daily`. Settings omitted from the mapping
use defaults: 10000 capital, ZERO bps, buy-and-hold, 252 periods, zero risk-free.
The runner explicitly overrides costs to 10 bps as a demonstration assumption.

Entry is at the first supplied close; first performance return is at the next
close. This excludes the return from the preceding year-end close to entry.
Fractional shares are permitted. Adjusted prices proxy dividend reinvestment;
do not add dividends again. Spread, slippage, taxes, FX and market impact are
not modelled separately. Ten bps is a hypothetical sensitivity input, not a
verified broker fee. There is no final forced liquidation. Daily mode also
rebalances at the final close.

Fees apply to actual dollars bought PLUS sold, not half-turnover. Entry invested
NAV = initial capital / (1 + fee rate). Rebalancing solves affordable post-cost
holdings, so purchases and fees are financed without borrowing.

Returned keys: `equity_curve`, `portfolio_returns`, `benchmark_equity_curve`,
`benchmark_returns`, `metrics`, `benchmark_metrics`, `assumptions`.
Returns and metrics use decimal fractions. Max drawdown is a POSITIVE loss
magnitude. Total return and drawdown include entry fees against original capital.
CAGR uses elapsed calendar time (365.25 days/year). Volatility uses sample standard
deviation times sqrt(252); Sharpe uses effective periodic risk-free rate. Initial
entry fee is not fabricated into a daily return, so daily volatility/Sharpe do
not include it. Insufficient/constant returns produce zero Sharpe by convention,
not a claim that a risk-adjusted ratio is economically defined. One-date CAGR
is NaN. Adjacent supplied closes are treated as periods; no calendar completeness
is verified.

## Before submission

Confirm asset choice, dates, currency, fee/rebalancing rules and ML/real-time-data
requirements with the group and brief. NAS and instructor PDFs were unavailable
while this implementation was completed; earlier extracted requirements guided
scope. The current runner is historical end-of-day, not a real-time feed.
Connect B's actual MPT weights and C's UI, independently review calculations,
and disclose accepted AI assistance using the required Word declaration.
Do not claim that this module alone completes all assignment requirements.
