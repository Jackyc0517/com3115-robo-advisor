# Dashboard integration

The dashboard opens with a labelled Balanced example, calculated from the four ETFs in the team study. Learners can explore the allocation, backtest and market data immediately. An optional dialog applies a personal risk profile to the same dashboard.

## System architecture

```mermaid
flowchart TD
    User[Learner] --> UI[Streamlit dashboard]
    UI --> Questions[Questionnaire and risk scoring]
    Balanced[Balanced example policy] --> MPT
    Yahoo[Yahoo Finance daily closes] --> Data[yfinance download and Part A validation]
    Data --> Estimate[Estimation prices through 2022]
    Estimate --> EDA[Summary statistics and correlations]
    Estimate --> MPT[Part B Markowitz optimiser]
    Questions --> MPT
    MPT -->|ETF weights| BT[Part A backtest with equal-weight benchmark]
    Data -->|2024–2025 adjusted closes| BT
    Data -->|Recent daily closes, separate request| UI
    Data -->|Trailing three years of daily prices| Current[Current weights for the active risk profile]
    Questions --> Current
    Balanced --> Current
    Current --> UI
    EDA --> UI
    MPT -->|Weights and estimated risk and return| UI
    BT -->|Equity curves and realised metrics| UI
```

## Running the demonstration

Install the pinned dependencies in a Python 3.11 or 3.12 environment and launch `python -m streamlit run app.py` from the repository root. Historical prices load on first visit and are cached for one hour. Recent prices are requested separately. The offline test suite runs with `python -m pytest -q`.

1. In **Overview**, compare the Balanced example with the equal-weight benchmark and inspect the four ETF weights. Open the assumptions and model estimates for details.
2. Choose **Create my portfolio**, answer the eight questions and select **Apply profile**. The dialog closes and the dashboard displays the calculated personal profile.
3. Choose **Edit my profile** to compare another profile. Cancel, Esc and the close button discard the current draft. The previously applied portfolio remains visible until a new calculation succeeds.
4. In **Market data**, inspect the source timestamp, adjusted closes and estimation-period correlations. **Check recent closes** retrieves completed trading dates separately from the backtest.
5. Open **Current allocation** and select **Calculate current weights**. Inspect the ETF weights, latest trading date used and estimation window. Changing the risk profile clears this estimate until the next calculation.

## Visual design

The design uses a new hash-design 0.2.0 dashboard draw from the seed `com3115-part-c-portfolio-desk-v1`. The Wall display direction sets a 3:2 chart-to-holdings layout on wide screens, a single column on small screens, a blue-grey palette and an ink-on-blue title. Rock Salt, Josefin Sans and Courier Prime are served locally with licences in `static/fonts/`.

To inspect the design brief with the hash-design CLI, run `hash-design brief b91a6b6682bfa7d75f13f5ef48a469dde3527e018f5485add465a7b79b1d02f8 --scenario dashboard --reduced-motion`.

## Study periods and interpretation

The historical study requests adjusted daily closes for VTI, VXUS, IEF and SHY from 2015 through 2025. Its optimiser and exploratory statistics use dates through 2022, reserve 2023 and evaluate the weights on 2024–2025 prices using the execution settings in `run_part_b.py`. For the separate current estimate, the same optimiser uses the active risk profile and the latest three years of available daily prices, excluding the current New York calendar date. Three years is a demonstration setting. See [Study findings](STUDY_FINDINGS.md) for volatility, return and drawdown comparisons.

The risk score is an educational indicator. Historical mean and volatility estimates do not establish future performance. The team's current choice is classical mean-variance optimisation. The UI does not train a regression model or construct a full efficient-frontier curve.

## Course evidence still needed

- **Week 4**. This diagram describes the implemented system. The team should check its submitted proposal for the problem statement, audience and technology choices.
- **MILO (d)**. The Track 2 example allows MPT or regression. The highest analytics descriptor also mentions ML accuracy and justification. Document the choice of MPT, its constraints, the benchmark, held-out results and limitations. Confirm the expected ML evidence with the lecturer.
- **Market-data frequency**. The concept mentions real-time data. The UI labels the date and source of the latest daily closes. Confirm whether this frequency meets the demonstration requirement.
- **Week 13 and MILO (c)**. Complete the group technical report covering implementation challenges, regulatory implications, a compliance strategy and future scalability. Rehearse the live demo and verify repository access for the assessor.

AI assistance was used to draft the Part C dashboard, its interface tests and this technical note. The team should follow the course's required declaration format if one is specified.
