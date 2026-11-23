# Portfolio study findings

## Estimation-period market data

Part A retrieved 2,014 adjusted daily closing prices per ETF from Yahoo Finance via yfinance for 2 January 2015 to 30 December 2022. The first return uses the 5 January close, giving 2,013 daily returns. In a retrieval on 23 November 2026, annualised volatility was 18.99% for VTI, 18.18% for VXUS, 6.32% for IEF and 1.25% for SHY. The strongest positive daily-return correlation was between VTI and VXUS (0.877). These two funds moved together more closely than any other pair in this sample. These figures use the sample standard deviation and 252 trading periods per year.

## Held-out comparison

The two result CSVs in `part_b_handoff.zip` record five Markowitz allocations estimated through 2022 and evaluated from 2 January 2024 to 31 December 2025. The team reserved 2023. All portfolios use the same four ETFs, buy-and-hold execution and a 10 basis point fee on traded value. Maximum drawdown is the largest historical peak-to-trough loss, shown as a positive magnitude.

| Allocation | Estimated annual volatility | Test total return | Test maximum drawdown | Test Sharpe |
|---|---:|---:|---:|---:|
| Conservative | 4.78% | 17.35% | 4.34% | 1.63 |
| Moderately conservative | 5.77% | 19.84% | 5.76% | 1.59 |
| Balanced | 7.45% | 23.44% | 7.83% | 1.50 |
| Growth | 7.85% | 24.23% | 8.12% | 1.48 |
| Aggressive | 13.46% | 34.77% | 12.12% | 1.37 |
| Equal-weight benchmark | — | 25.77% | 7.63% | 1.51 |

The conservative allocation held about 40% in SHY and recorded the smallest drawdown. The aggressive allocation held about 40% in VTI and 36% in VXUS. It was the only profile to exceed the benchmark's total return and had the largest drawdown. The balanced portfolio earned 2.32 percentage points less than equal weight, calculated from the unrounded CSV values.

## Interpretation

The estimates depend on historical means and correlations, a 50% shrinkage of asset means toward the cross-sectional average, and a 40% per-asset cap. The single two-year test window gives one observation of how each allocation behaved. It does not establish a persistent advantage or validate the questionnaire as a suitability assessment. The handoff contains rounded report figures and full-precision result CSVs. To reproduce a later run, retain its retrieval timestamp and input prices, since providers can revise adjusted history.
