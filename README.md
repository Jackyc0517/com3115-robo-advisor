# COM3115 Robo-Advisor

An educational Streamlit dashboard for ETF portfolio allocation. It opens with a Balanced example; an optional questionnaire lets the user apply a different risk profile. The app shows the resulting allocation and historical performance against an equal-weight benchmark. It does not execute trades or provide investment advice.

## Quick start

From the repository root (macOS/Linux; verified on Python 3.13.9):

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open the local URL printed by Streamlit. The dashboard and report runner need network access to Yahoo Finance. The automated tests use offline fixtures:

```sh
python -m pytest -q -W error
```

## Demonstration

1. In **Overview**, compare the Balanced example with the equal-weight benchmark. Open the assumptions and model estimates for the backtest details.
2. Choose **Create my portfolio**, answer the eight questions and select **Apply profile**. The allocation and historical results update to match the selected profile. Cancel, Esc or the close button discards an unsubmitted draft. A failed recalculation does not replace the applied portfolio.
3. In **Market data**, inspect adjusted closes, their source and retrieval time, and the estimation-period statistics and correlations. **Check recent closes** loads recent daily closes separately.
4. In **Current allocation**, select **Calculate current weights** for a separate three-year estimate through the previous New York calendar day. Changing the risk profile clears the current estimate until it is recalculated. It does not change the historical study window.

Historical prices load on first visit and market-data downloads may be cached for one hour. If the historical download fails, retry it from Overview; the questionnaire, recent prices and current allocation remain accessible. Recent prices and current estimates are not live quotes or evidence of intraday execution.

## Code map and interfaces

| Owner | Files | Responsibility |
| --- | --- | --- |
| A | `data.py`, `backtest.py` | Download and validate adjusted daily prices, compute exploratory statistics and evaluate supplied weights out of sample. |
| B | `risk.py`, `optimizer.py` | Score questionnaire answers and calculate long-only Markowitz allocations. |
| C | `app.py`, `study_notes.py`, `dashboard.css`, `.streamlit/`, `static/fonts/` | Run the dashboard, connect the modules and present the results. Font licences are included alongside the assets. |
| Shared | `config.py`, `requirements.txt`, `tests/` | Study dates, assets, execution settings, dependencies and regression tests. |
| Reporting | `scripts/run_part_b.py`, `STUDY_FINDINGS.md` | Export the five risk-band results and explain the historical comparison. |

- `load_prices(tickers, start, end)` uses an exclusive end date and returns a DataFrame of finite positive adjusted prices with unique ticker columns and a sorted, unique, timezone-naive trading-date index. Source and adjustment details are recorded in its metadata; failed downloads do not fall back to fabricated prices.
- `score_risk(answers)` accepts question IDs mapped to option values. Its result supplies the optimiser's risk policy.
- `optimize_portfolio(estimation_prices, risk_profile)` returns ticker-labelled weights, annual return and volatility estimates, and estimation metadata. Infeasible inputs or solutions produce explicit errors.
- `run_backtest(test_prices, weights, settings)` aligns weights by ticker and returns portfolio and benchmark curves, returns, metrics and execution assumptions. Values use decimal fractions internally; the UI formats percentages.

## Historical study and reproducibility

The study uses Yahoo Finance adjusted daily closes for VTI, VXUS, IEF and SHY (USD). It uses 2015–2022 for estimation and EDA, reserves 2023 without tuning, and evaluates the weights on 2024–2025 prices. The model is long-only and fully invested, with a 40% cap per asset. The backtest invests USD 10,000 at the first test close and follows buy-and-hold with a 10 basis point trading fee. The equal-weight benchmark follows the same execution rules. Annualisation uses 252 trading periods; the Sharpe ratio uses a zero risk-free rate. Adjusted returns are used without adding dividends again. See `config.py` and `backtest.py` for details.

To regenerate the five profiles' `allocations.csv`, `metrics.csv` and `run_metadata.json`:

```sh
python -m scripts.run_part_b --output outputs/part_b
```

See [Study findings](STUDY_FINDINGS.md) for the reported comparisons and the archived CSVs referenced there. A fresh run fetches data again; a provider revision can change the results. The risk score is educational, historical results do not establish future performance, and the dashboard uses classical mean–variance optimisation rather than training a regression model or plotting a full efficient frontier.

## Course handoff

- Confirm with the lecturer whether adjusted daily closes and the chosen classical MPT approach satisfy the course's market-data and analytics expectations. The prototype does not supply live quotes, intraday signals or trade execution.
- Keep the technical report, regulatory analysis and live-demo preparation separate from this run guide. Verify that the assessor can access the repository.
- AI assistance was used to draft the Part C dashboard, interface tests and technical documentation, and to reorganise the repository. Follow the course's declaration format for the full record of assistance.
