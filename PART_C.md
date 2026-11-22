# Dashboard integration

This COM3115 prototype helps a learner investigate how their risk tolerance changes a four-ETF portfolio. The learner answers eight questions, inspects the resulting allocation and compares its historical performance with an equally weighted portfolio.

## System architecture

```mermaid
flowchart TD
    User[Learner] --> UI[Streamlit dashboard]
    UI --> Questions[Questionnaire and risk scoring]
    Yahoo[Yahoo Finance daily closes] --> Data[yfinance download and Part A validation]
    Data --> Estimate[Estimation prices through 2022]
    Estimate --> EDA[Summary statistics and correlations]
    Estimate --> MPT[Part B Markowitz optimiser]
    Questions --> MPT
    MPT -->|ETF weights| BT[Part A backtest with equal-weight benchmark]
    Data -->|2024–2025 adjusted closes| BT
    Data -->|Recent daily closes, separate request| UI
    EDA --> UI
    MPT -->|Weights and estimated risk and return| UI
    BT -->|Equity curves and realised metrics| UI
```

## Running the demonstration

Install the pinned dependencies in a Python 3.11 or 3.12 environment and launch `python -m streamlit run app.py`. The dashboard requests prices only after a user action. The offline test suite runs with `python -m pytest -q`.

1. Open **Market data** and choose **Load historical prices**. Show the source, retrieval time, adjusted closes and the estimation-period statistics and correlations.
2. In **Portfolio study**, answer all eight questions and select **Calculate allocation**. Explain how the risk score maps to a risk band and how the risk-aversion coefficient affects the Markowitz objective.
3. Show the allocations next to the model estimates. Scroll to the held-out backtest and compare both curves, total return and maximum drawdown. Both strategies use the same trading dates, initial capital and fees.
4. Change an answer. The previous results clear. Calculate again to see the effect of the revised profile.
5. In **Market data**, select **Check recent closes** to show the latest trading date returned by the provider. The recent view uses completed daily sessions and a one-hour cache.

## Study periods and interpretation

The team configuration requests adjusted daily closes for VTI, VXUS, IEF and SHY from 2015 through 2025. The optimiser and exploratory statistics use dates through 2022. The team reserves 2023 for validation. The dashboard evaluates the resulting weights on 2024–2025 prices using the execution settings in `run_part_b.py`. Checking more recent prices does not refit that historical portfolio.

The risk score is an educational indicator. Historical mean and volatility estimates do not establish future performance. The team's current choice is classical mean-variance optimisation. The UI does not train a regression model or construct a full efficient-frontier curve.

## Course evidence still needed

- **Week 4**. This diagram describes the implemented system. The team should check its submitted proposal for the problem statement, audience and technology choices.
- **MILO (d)**. The Track 2 example allows MPT or regression. The highest analytics descriptor also mentions ML accuracy and justification. Document the choice of MPT, its constraints, the benchmark, held-out results and limitations. Confirm the expected ML evidence with the lecturer.
- **Market-data frequency**. The concept mentions real-time data. The UI labels the date and source of the latest daily closes. Confirm whether this frequency meets the demonstration requirement.
- **Week 13 and MILO (c)**. Complete the group technical report covering implementation challenges, regulatory implications, a compliance strategy and future scalability. Rehearse the live demo and verify repository access for the assessor.

AI assistance was used to draft the Part C dashboard, its interface tests and this technical note. The team should follow the course's required declaration format if one is specified.
