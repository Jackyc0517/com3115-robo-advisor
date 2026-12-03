"""Compare the frozen four-ETF study with one additional, preselected US listing."""
import pandas as pd

from backtest import run_backtest
from config import (BACKTEST_SETTINGS, CURRENCY, END_EXCLUSIVE, ESTIMATION_END, START,
                    TEST_END, TEST_START, TICKERS, VALIDATION_END)
from data import validate_prices
from optimizer import optimize_portfolio


CANDIDATES = {
    "GLD": {"ticker": "GLD", "name": "SPDR Gold Shares", "asset_class": "Gold bullion",
            "currency": "USD", "exchange_market": "United States",
            "source_url": "https://www.ssga.com/us/en/intermediary/etfs/spdr-gold-shares-gld"},
    "TIP": {"ticker": "TIP", "name": "iShares TIPS Bond ETF",
            "asset_class": "US inflation-protected Treasury bonds",
            "currency": "USD", "exchange_market": "United States",
            "source_url": "https://www.ishares.com/us/products/239467/ishares-tips-bond-etf"},
    "VNQ": {"ticker": "VNQ", "name": "Vanguard Real Estate ETF",
            "asset_class": "US real estate equities",
            "currency": "USD", "exchange_market": "United States",
            "source_url": "https://investor.vanguard.com/investment-products/etfs/profile/vnq"},
}


def _study_prices(prices, tickers, label):
    try:
        checked = validate_prices(prices, tickers, START, END_EXCLUSIVE)
    except ValueError as exc:
        raise ValueError(f"{label} price history is invalid: {exc}.") from exc
    currency = checked.attrs.get("currency")
    if currency and str(currency).upper().split()[:1] != [CURRENCY]:
        raise ValueError(f"{label} must use USD prices to match the historical study.")
    adjustment = str(checked.attrs.get("adjustment", "")).strip().lower()
    if adjustment in ("close", "raw") or any(
            term in adjustment for term in ("unadjusted", "not adjusted", "raw close", "auto_adjust=false")):
        raise ValueError(f"{label} must use split- and dividend-adjusted closes.")
    return checked


def _metrics(metrics):
    percentages = ("total_return", "cagr", "annualized_volatility", "max_drawdown")
    return {
        **{key + "_pct": float(metrics[key]) * 100 for key in percentages},
        "sharpe_ratio": float(metrics["sharpe_ratio"]),
    }


def _summary(allocation, backtest):
    weights = allocation["weights"]
    opening = float(backtest["equity_curve"].iloc[0])
    return {
        "tickers": list(weights.index),
        "weights_pct": {ticker: float(weight) * 100 for ticker, weight in weights.items()},
        "opening_value_usd": opening,
        "opening_holdings_usd": {ticker: float(weight) * opening for ticker, weight in weights.items()},
        "equal_weights_pct": {ticker: 100 / len(weights) for ticker in weights.index},
        "metrics": _metrics(backtest["metrics"]),
        "equal_weight_metrics": _metrics(backtest["benchmark_metrics"]),
    }


def run_asset_experiment(baseline_prices, candidate_prices, ticker, risk_profile, settings, *,
                         include_curves=False):
    """Run two optimisations and backtests on the same dates, policy and execution settings.

    Supply adjusted USD closes from the study loader. The four original price columns
    come exclusively from the frozen dashboard snapshot. The candidate must cover
    its full trading calendar, including the reserved year. Nothing in that year is
    used for fitting or evaluation. Returns and drawdowns are reported in percent,
    Sharpe in ratio units, and every difference is expanded minus baseline.
    By default return the compact, JSON-compatible snapshot. With include_curves,
    also return the four daily net asset value series as a separate DataFrame.
    """
    if not isinstance(ticker, str) or ticker not in CANDIDATES:
        raise ValueError("Choose one candidate from GLD, TIP or VNQ.")
    base = _study_prices(baseline_prices, TICKERS, "Baseline")
    candidate = _study_prices(candidate_prices, [ticker], ticker)
    missing = base.index.difference(candidate.index)
    if len(missing):
        first = missing[0].date().isoformat()
        dates = "date" if len(missing) == 1 else "dates"
        raise ValueError(f"{ticker} is missing {len(missing)} baseline trading {dates}, "
                         f"starting {first}. The comparison needs complete daily coverage.")
    if not candidate.index.equals(base.index):
        raise ValueError(f"{ticker} contains extra dates outside the baseline trading calendar. "
                         "Both histories must use the same trading dates.")

    expanded = base.assign(**{ticker: candidate[ticker]})
    estimation = expanded.loc[START:ESTIMATION_END]
    test = expanded.loc[TEST_START:TEST_END]
    if len(test) < 3:
        raise ValueError("The comparison needs at least three test-period daily closes "
                         "to calculate sample volatility.")
    if not isinstance(risk_profile, dict):
        raise ValueError("Choose a risk profile or enter the same model settings for both portfolios.")
    base_symbols = list(TICKERS)
    base_model = optimize_portfolio(estimation[base_symbols], risk_profile)
    expanded_model = optimize_portfolio(estimation, risk_profile)
    base_test = run_backtest(test[base_symbols], base_model["weights"], settings)
    expanded_test = run_backtest(test, expanded_model["weights"], settings)
    baseline = _summary(base_model, base_test)
    augmented = _summary(expanded_model, expanded_test)
    delta = {
        "weights_pp": {symbol: weight - baseline["weights_pct"].get(symbol, 0.0)
                       for symbol, weight in augmented["weights_pct"].items()},
    }
    for field in ("metrics", "equal_weight_metrics"):
        delta[field] = {key: value - baseline[field][key] for key, value in augmented[field].items()}

    meta = base_model["metadata"]
    snapshot = {
        "candidate": dict(CANDIDATES[ticker]),
        "period": {
            "estimation_start": estimation.index[0].date().isoformat(),
            "estimation_end": estimation.index[-1].date().isoformat(),
            "estimation_price_rows": len(estimation),
            "reserved_year": int(VALIDATION_END[:4]),
            "test_start": test.index[0].date().isoformat(),
            "test_end": test.index[-1].date().isoformat(),
            "test_price_rows": len(test),
        },
        "model": {"method": meta["method"], "risk_band": meta["risk_band"],
                  "risk_label": meta["risk_label"], "risk_aversion": meta["risk_aversion"],
                  "max_weight_pct": meta["constraints"]["max_weight"] * 100},
        "execution": {"currency": CURRENCY,
                      **{key: base_test["assumptions"][key] for key in BACKTEST_SETTINGS}},
        "baseline": baseline, "expanded": augmented, "delta": delta,
    }
    if not include_curves:
        return snapshot
    curves = pd.DataFrame({
        "baseline": base_test["equity_curve"], "expanded": expanded_test["equity_curve"],
        "baseline_equal_weight": base_test["benchmark_equity_curve"],
        "expanded_equal_weight": expanded_test["benchmark_equity_curve"],
    })
    return snapshot, curves
