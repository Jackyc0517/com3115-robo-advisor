"""Plain-language observations for the portfolio study."""

from itertools import combinations
from math import isfinite, sqrt

from config import CURRENCY
from data import ANNUALIZATION


def market_brief_facts(prices, ticker):
    """Summarise one instrument over the same adjusted-close window as the market chart."""
    closes = prices[ticker]
    losses = 1 - closes / closes.cummax()
    trough = losses.idxmax()
    peak = closes.loc[:trough].idxmax()
    return {
        "ticker": ticker, "window": [str(closes.index[0].date()), str(closes.index[-1].date())],
        "currency": CURRENCY, "provider": prices.attrs["provider"], "trading_closes": len(closes),
        "first_adjusted_close": round(float(closes.iloc[0]), 4), "last_adjusted_close": round(float(closes.iloc[-1]), 4),
        "close_change_pct": round(float(closes.iloc[-1] / closes.iloc[0] - 1) * 100, 4),
        "annualized_volatility_pct": round(float(closes.pct_change().iloc[1:].std()) * sqrt(ANNUALIZATION) * 100, 4),
        "max_drawdown_pct": round(float(losses.loc[trough]) * 100, 4),
        "drawdown_peak": str(peak.date()), "drawdown_trough": str(trough.date()),
    }


def explain_eda(summary) -> str:
    """Describe observed volatility and daily-return correlation during estimation."""
    volatility = summary["descriptive_stats"]["annualized_volatility"]
    leader = volatility.idxmax()
    text = (
        f"During estimation, {leader} had annualised volatility of "
        f"{volatility.loc[leader]:.2%}, the highest observed in this asset set."
    )
    correlation = summary["correlation"]
    pairs = (
        (correlation.at[left, right], left, right)
        for left, right in combinations(correlation.columns, 2)
    )
    highest = max((pair for pair in pairs if isfinite(pair[0])), default=None)
    if highest is None:
        return text + " No pair had a defined daily-return correlation."
    value, left, right = highest
    return text + f" The highest pairwise daily-return correlation was {value:.2f} ({left} and {right})."


def explain_backtest(result) -> str:
    """Compare the selected allocation with the benchmark on the same test dates."""
    portfolio = result["metrics"]
    benchmark = result["benchmark_metrics"]
    return (
        f"Over the held-out period, the portfolio returned {portfolio['total_return']:.2%} "
        f"versus {benchmark['total_return']:.2%} for the equal-weight benchmark. "
        f"Its largest peak-to-trough loss was {portfolio['max_drawdown']:.2%}, "
        f"compared with {benchmark['max_drawdown']:.2%} for the benchmark."
    )
