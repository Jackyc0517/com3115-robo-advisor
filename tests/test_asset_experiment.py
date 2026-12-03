"""Offline four-versus-five comparisons using the existing model and execution engine."""
import json

import numpy as np
import pandas as pd
import pytest

from asset_experiment import CANDIDATES, run_asset_experiment
from backtest import run_backtest
from config import BACKTEST_SETTINGS, END_EXCLUSIVE, ESTIMATION_END, START, TEST_END, TEST_START, TICKERS
from optimizer import optimize_portfolio


PROFILE = {"band": "balanced", "risk_aversion": 7.0, "max_weight": 0.34}


@pytest.fixture
def prices():
    dates = pd.bdate_range(START, END_EXCLUSIVE, inclusive="left")
    rng = np.random.default_rng(1501)
    factors = rng.normal(0.0002, 0.007, (len(dates), 5))
    frame = pd.DataFrame(100 * (1 + factors).cumprod(axis=0), index=dates, columns=[*TICKERS, "GLD"])
    frame.attrs.update(provider="Offline fixture", currency="USD (assumed; not verified)",
                       adjustment="Adjusted Close from auto_adjust=True (splits and dividends)")
    return frame[list(TICKERS)], frame[["GLD"]]


@pytest.mark.parametrize("ticker", CANDIDATES)
def test_matches_independent_runs_and_both_equal_weight_benchmarks(prices, ticker):
    base, gold = prices
    candidate = gold.rename(columns={"GLD": ticker})
    original = base.copy()
    settings = {**BACKTEST_SETTINGS, "initial_value": 13500, "transaction_cost_bps": 27}
    result, curves = run_asset_experiment(base, candidate, ticker, PROFILE, settings, include_curves=True)
    for key, history in (("baseline", base), ("expanded", base.join(candidate))):
        estimate = optimize_portfolio(history.loc[:ESTIMATION_END], PROFILE)
        backtest = run_backtest(history.loc[TEST_START:TEST_END], estimate["weights"], settings)
        side = result[key]
        assert side["opening_value_usd"] == pytest.approx(settings["initial_value"] / (1 + 27 / 10000))
        assert side["opening_holdings_usd"] == pytest.approx(
            (estimate["weights"] * backtest["equity_curve"].iloc[0]).to_dict())
        pd.testing.assert_series_equal(curves[key], backtest["equity_curve"], check_names=False)
        pd.testing.assert_series_equal(curves[key + "_equal_weight"], backtest["benchmark_equity_curve"],
                                       check_names=False)
        assert side["tickers"] == list(history.columns)
        assert side["weights_pct"] == pytest.approx((estimate["weights"] * 100).to_dict())
        assert all(weight <= 34.000001 for weight in side["weights_pct"].values())
        assert side["equal_weights_pct"] == dict.fromkeys(history, 100 / len(history.columns))
        for field, source in (("metrics", "metrics"), ("equal_weight_metrics", "benchmark_metrics")):
            for metric, value in backtest[source].items():
                name = metric if metric == "sharpe_ratio" else metric + "_pct"
                assert side[field][name] == pytest.approx(value if name == "sharpe_ratio" else value * 100)
                if key == "expanded":
                    assert result["delta"][field][name] == pytest.approx(
                        side[field][name] - result["baseline"][field][name])
    for symbol, weight in result["expanded"]["weights_pct"].items():
        assert result["delta"]["weights_pp"][symbol] == pytest.approx(
            weight - result["baseline"]["weights_pct"].get(symbol, 0))
    assert result["candidate"] == CANDIDATES[ticker]
    assert result["period"]["estimation_price_rows"] == len(base.loc[:ESTIMATION_END])
    assert result["period"]["test_price_rows"] == len(base.loc[TEST_START:TEST_END])
    assert result["period"]["reserved_year"] == 2023
    assert result["model"]["risk_aversion"] == 7 and result["model"]["max_weight_pct"] == 34
    assert result["execution"] == {"currency": "USD", **settings}
    pd.testing.assert_frame_equal(base, original)
    assert not any(column in result for column in ("equity_curve", "curves", "benchmark_equity_curve"))
    json.dumps(result, allow_nan=False)
    assert result == run_asset_experiment(base, candidate, ticker, PROFILE, settings)


def test_reserved_prices_do_not_affect_results_and_later_test_prices_do_not_change_weights(prices):
    base, candidate = prices
    initial = run_asset_experiment(base, candidate, "GLD", PROFILE, BACKTEST_SETTINGS)
    for history in (base, candidate):
        history.loc["2023"] *= 2
    assert run_asset_experiment(base, candidate, "GLD", PROFILE, BACKTEST_SETTINGS) == initial
    for history in (base, candidate):
        history.loc["2025"] *= 1.1
    changed = run_asset_experiment(base, candidate, "GLD", PROFILE, BACKTEST_SETTINGS)
    for key in ("baseline", "expanded"):
        assert changed[key]["weights_pct"] == initial[key]["weights_pct"]
        assert changed[key]["metrics"]["total_return_pct"] > initial[key]["metrics"]["total_return_pct"]


@pytest.mark.parametrize("year", ["2015", "2023", "2025"])
def test_one_missing_date_in_any_period_cannot_shorten_the_study(prices, year):
    base, candidate = prices
    missing = candidate.loc[year].index[0]
    with pytest.raises(ValueError, match=rf"GLD is missing 1 baseline trading date.*{missing.date()}"):
        run_asset_experiment(base, candidate.drop(missing), "GLD", PROFILE, BACKTEST_SETTINGS)


def test_rejects_unmatched_history_policy_and_unavailable_candidate(prices):
    base, candidate = prices
    with pytest.raises(ValueError, match="extra dates"):
        run_asset_experiment(base.iloc[1:], candidate, "GLD", PROFILE, BACKTEST_SETTINGS)
    with pytest.raises(ValueError, match="GLD, TIP or VNQ"):
        run_asset_experiment(base, candidate, "VTI", PROFILE, BACKTEST_SETTINGS)
    with pytest.raises(ValueError, match="4 assets"):
        run_asset_experiment(base, candidate, "GLD", {**PROFILE, "max_weight": 0.2}, BACKTEST_SETTINGS)
    with pytest.raises(ValueError, match="GLD price history is invalid"):
        run_asset_experiment(base, candidate.rename(columns={"GLD": "TIP"}), "GLD", PROFILE, BACKTEST_SETTINGS)
    candidate.iloc[10, 0] = np.nan
    with pytest.raises(ValueError, match="strictly positive and not missing"):
        run_asset_experiment(base, candidate, "GLD", PROFILE, BACKTEST_SETTINGS)


@pytest.mark.parametrize(("attribute", "value", "message"), [
    ("currency", "EUR", "USD"), ("adjustment", "Unadjusted Close", "adjusted closes"),
])
def test_rejects_declared_incompatible_price_metadata(prices, attribute, value, message):
    base, candidate = prices
    candidate.attrs[attribute] = value
    with pytest.raises(ValueError, match=message):
        run_asset_experiment(base, candidate, "GLD", PROFILE, BACKTEST_SETTINGS)
