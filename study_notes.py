"""Plain-language observations for the portfolio study."""

from itertools import combinations
from math import isfinite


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
