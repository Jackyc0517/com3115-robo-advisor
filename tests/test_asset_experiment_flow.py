"""Verify the dashboard's shared ETF selection through its public controls."""
from unittest.mock import Mock

import pytest

import data
from config import TICKERS
from current_allocation import current_plan
from test_app import market, open_app
from test_study_actions import run_tool


def choose(app, symbol):
    app.radio(key="asset_universe_choice").set_value(symbol).run()
    assert not app.exception
    return app.session_state


def test_overview_compares_under_applied_settings_and_refreshes_both_portfolios(market):
    app = open_app()
    state = choose(app, "TIP")
    first_run = state["asset_experiment"]["requestId"]
    run_tool(app, "backtest", capital=15000, feeBps=4, rebalance="daily")
    result = state["asset_experiment"]
    profile, allocation, original = state["result"]
    assert result["requestId"] != first_run
    assert result["model"]["risk_label"] == profile["label"]
    assert result["execution"]["initial_value"] == 15000
    assert result["execution"]["transaction_cost_bps"] == 4
    assert result["execution"]["rebalance"] == "daily"
    assert result["baseline"]["metrics"]["total_return_pct"] == pytest.approx(original["metrics"]["total_return"] * 100)
    assert result["expanded"]["tickers"] == [*allocation["weights"].index, "TIP"]
    assert "Return with TIP" in [metric.label for metric in app.tabs[0].metric]
    assert list(state["asset_experiment_prices"]) == [*TICKERS, "TIP"]
    assert app.selectbox(key="market_focus").value == "TIP"
    app.selectbox(key="market_focus").select("SHY").run()
    assert app.selectbox(key="market_focus").value == "SHY"
    app.button(key="preset_conservative").click().run()
    assert not app.exception
    assert state["asset_experiment"]["model"]["risk_label"] == "Conservative"
    assert state["asset_experiment"]["ticker"] == "TIP"
    assert len(market) == 2


def test_linked_market_and_current_allocation_follow_candidate_and_reset(market):
    app = open_app()
    app.button(key="recent_prices").click().run()
    app.button(key="current_allocation").click().run()
    for symbol in ("GLD", "TIP", "VNQ", "Original"):
        state = choose(app, symbol)
        symbols = [*TICKERS] if symbol == "Original" else [*TICKERS, symbol]
        assert list(state["recent"]) == symbols
        assert app.selectbox(key="market_focus").options == symbols
        result = state["current_result"]
        assert list(result["weights"].index) == symbols
        plan = current_plan(result, 12345.67)
        assert sum(plan["target_amounts"].values()) == pytest.approx(12345.67)
        shares = plan["weights_pct"]
        mix = plan["asset_mix_pct"]
        assert mix["stocks"] == pytest.approx(sum(shares.get(t, 0) for t in ("VTI", "VXUS", "VNQ")), abs=.002)
        assert mix["bonds"] == pytest.approx(sum(shares.get(t, 0) for t in ("IEF", "SHY", "TIP")), abs=.002)
        assert mix.get("gold", 0) == shares.get("GLD", 0)
    assert "asset_experiment" not in state and "asset_experiment_prices" not in state
    assert "Historical total return" in [metric.label for metric in app.tabs[0].metric]


def test_ai_suggestion_requires_explicit_selection(market, monkeypatch):
    suggest = Mock(return_value={"ticker": "GLD", "reason": "Explore gold exposure."})
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-test-placeholder")
    monkeypatch.setattr("comparison_controls.suggest_asset_candidate", suggest)
    app = open_app()
    app.text_input(key="etf_research_question").set_value("Explore gold").run()
    app.button(key="request_etf_suggestion").click().run()
    assert not app.exception and suggest.call_args.args[0] == "Explore gold"
    assert "asset_experiment" not in app.session_state and len(market) == 1
    app.button(key="use_etf_suggestion").click().run()
    assert not app.exception and app.session_state["asset_experiment"]["ticker"] == "GLD"


def test_missing_candidate_reverts_every_view_and_can_retry(market, monkeypatch):
    app = open_app()
    choose(app, "TIP")
    app.button(key="current_allocation").click().run()
    load = data.load_prices

    def incomplete(tickers, start, end):
        prices = load(tickers, start, end)
        return prices.iloc[1:] if tuple(tickers) == ("VNQ",) else prices

    monkeypatch.setattr(data, "load_prices", incomplete)
    state = choose(app, "VNQ")
    assert "missing" in state["comparison_error"] and "asset_experiment" not in state
    assert app.selectbox(key="market_focus").options == list(TICKERS)
    assert list(state["current_result"]["weights"].index) == list(TICKERS)
    monkeypatch.setattr(data, "load_prices", load)
    app.button(key="retry_comparison").click().run()
    assert not app.exception and state["asset_experiment"]["ticker"] == "VNQ"
    assert "comparison_error" not in state and app.selectbox(key="market_focus").value == "VNQ"
