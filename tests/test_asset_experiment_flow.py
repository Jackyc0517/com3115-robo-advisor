"""Exercise ETF comparisons through the same workbench events as the browser."""
from unittest.mock import Mock

import pandas as pd
import pytest

import data
from test_app import market, open_app
from test_study_actions import run_tool


def test_manual_comparison_uses_applied_settings_and_keeps_dashboard(market):
    app = open_app()
    run_tool(app, "backtest", capital=15000, feeBps=4, rebalance="daily")
    run_tool(app, "model", riskAversion=1, maxWeightPct=25)
    profile, allocation, original = app.session_state["result"]
    view = run_tool(app, "asset_compare", ticker="TIP")
    result = view["assetExperiment"]
    assert not view["assetAIAvailable"]
    assert result["requestId"] == view["actionResult"]["requestId"]
    assert result["model"]["risk_label"] == profile["label"]
    assert result["model"]["risk_aversion"] == profile["risk_aversion"]
    assert result["model"]["max_weight_pct"] == pytest.approx(profile["max_weight"] * 100)
    assert result["execution"]["initial_value"] == 15000
    assert result["execution"]["transaction_cost_bps"] == 4
    assert result["execution"]["rebalance"] == "daily"
    assert result["baseline"]["metrics"]["total_return_pct"] == pytest.approx(original["metrics"]["total_return"] * 100)
    assert result["expanded"]["tickers"] == [*allocation["weights"].index, "TIP"]
    after = app.session_state["result"]
    pd.testing.assert_series_equal(after[1]["weights"], allocation["weights"])
    pd.testing.assert_series_equal(after[2]["equity_curve"], original["equity_curve"])

    invalid = run_tool(app, "asset_compare", ticker="NOT-A-CANDIDATE")
    assert invalid["assetExperiment"] is None and "candidate" in invalid["actionResult"]["error"]
    assert len(market) == 2  # The original snapshot and the one allowed candidate.


def test_suggestion_needs_confirmation_and_new_settings_clear_result(market, monkeypatch):
    suggest = Mock(return_value={"ticker": "GLD", "reason": "Explore gold exposure."})
    monkeypatch.setattr("asset_experiment_ai.suggest_asset_candidate", suggest)
    app = open_app()
    offered = run_tool(app, "asset_suggest", objective="Explore another asset class")
    assert offered["assetSuggestion"]["ticker"] == "GLD" and offered["assetExperiment"] is None
    assert len(market) == 1
    compared = run_tool(app, "asset_compare", ticker="GLD")
    assert compared["assetExperiment"]["ticker"] == "GLD"
    changed = run_tool(app, "backtest", capital=14000, feeBps=10, rebalance="buy_and_hold")
    assert changed["assetExperiment"] is None and changed["assetSuggestion"] is None
    stale = run_tool(app, "asset_compare", ticker="GLD", studyRevision=0)
    assert stale["assetExperiment"] is None and "changed" in stale["actionResult"]["error"]


def test_missing_prices_do_not_publish_a_comparison(market, monkeypatch):
    app = open_app()
    run_tool(app, "asset_compare", ticker="TIP")
    load = data.load_prices

    def incomplete(tickers, start, end):
        prices = load(tickers, start, end)
        return prices.iloc[1:] if tuple(tickers) == ("VNQ",) else prices

    monkeypatch.setattr(data, "load_prices", incomplete)
    failed = run_tool(app, "asset_compare", ticker="VNQ")
    assert failed["assetExperiment"] is None
    assert "missing" in failed["actionResult"]["error"]
    assert app.session_state["result"][1]["weights"].size == 4
