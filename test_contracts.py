"""Contracts for the shared modules after the Part B implementation."""
import importlib

import numpy as np
import pandas as pd
import pytest


def _synthetic_prices(days=300):
    """Deterministic synthetic prices for contract checks only."""
    rng = np.random.default_rng(3)
    returns = rng.normal(0.0004, 0.01, size=(days, 4))
    prices = 100 * np.cumprod(1 + returns, axis=0)
    index = pd.bdate_range("2015-01-02", periods=days)
    return pd.DataFrame(prices, index=index, columns=["VTI", "VXUS", "IEF", "SHY"])


def test_score_risk_returns_the_agreed_profile():
    risk = importlib.import_module("risk")
    answers = {question["id"]: "c" for question in risk.QUESTIONNAIRE}
    profile = risk.score_risk(answers)

    assert set(profile) == {
        "score", "min_score", "max_score", "band", "label",
        "risk_aversion", "max_weight",
    }
    assert profile["min_score"] <= profile["score"] <= profile["max_score"]
    assert profile["band"] in {band["band"] for band in risk.BANDS}


def test_optimize_portfolio_returns_the_agreed_result():
    optimizer = importlib.import_module("optimizer")
    risk = importlib.import_module("risk")
    prices = _synthetic_prices()
    profile = risk.score_risk({question["id"]: "c" for question in risk.QUESTIONNAIRE})

    result = optimizer.optimize_portfolio(prices, profile)

    assert set(result) == {
        "weights", "expected_return_annual", "volatility_annual", "metadata",
    }
    assert isinstance(result["weights"], pd.Series)
    assert list(result["weights"].index) == list(prices.columns)
    assert np.isclose(result["weights"].sum(), 1.0, rtol=0, atol=1e-10)
    assert (result["weights"] >= 0).all()


def test_optimizer_weights_are_accepted_by_the_backtest():
    optimizer = importlib.import_module("optimizer")
    backtest = importlib.import_module("backtest")

    prices = _synthetic_prices()
    result = optimizer.optimize_portfolio(prices, {"band": "balanced"})
    test_prices = prices.iloc[-60:]

    # The backtest rejects any weight set that is not long-only, fully invested
    # and within its 1e-10 sum tolerance; this asserts the two modules agree.
    backtest.run_backtest(
        test_prices,
        result["weights"],
        {"transaction_cost_bps": 10, "rebalance": "buy_and_hold"},
    )


def test_score_risk_rejects_incomplete_answers():
    risk = importlib.import_module("risk")
    with pytest.raises(ValueError, match="missing answers"):
        risk.score_risk({})


def test_optimize_portfolio_rejects_invalid_prices():
    optimizer = importlib.import_module("optimizer")
    with pytest.raises(TypeError):
        optimizer.optimize_portfolio(None, {})
