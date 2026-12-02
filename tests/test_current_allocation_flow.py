"""Exercise the current allocation budget, cent amounts and on-demand analysis offline."""
from decimal import Decimal
from unittest.mock import Mock
from xml.etree import ElementTree

import pandas as pd
import pytest
import streamlit as st

import data
import optimizer
import ai_insights
from ai_insights import InsightError
from config import BACKTEST_SETTINGS, TICKERS
from test_app import market, open_app
from test_study_actions import run_tool
from workbench_widget import chat, chat_view


def current_tab(app):
    return next(tab for tab in app.tabs if tab.label == "Current allocation")


def visible_amounts(app):
    markup = next(item.proto.body for item in current_tab(app).get("html") if 'class="holdings"' in item.proto.body)
    amounts = {}
    for row in ElementTree.fromstring(markup):
        ticker = row.find(".//b").text
        cash = row.find(".//small[@class='holding-cash']").text
        amounts[ticker] = Decimal(cash.removeprefix("$").replace(",", ""))
    return amounts


def test_current_budget_follows_historical_capital_until_edited(market, monkeypatch):
    solve = Mock(wraps=optimizer.optimize_portfolio)
    monkeypatch.setattr(optimizer, "optimize_portfolio", solve)
    app = open_app()
    field = app.number_input(key="current_capital")
    assert field.label == "Investment capital (USD)" and field.value == BACKTEST_SETTINGS["initial_value"]
    run_tool(app, "backtest", capital=18500.23, feeBps=10, rebalance="buy_and_hold")
    assert app.number_input(key="current_capital").value == 18500.23
    app.button(key="current_allocation").click().run()
    assert not app.exception and sum(visible_amounts(app).values()) == Decimal("18500.23")

    original_curve = app.session_state["result"][2]["equity_curve"].copy()
    original_weights = app.session_state["current_result"]["weights"].copy()
    calls, downloads = solve.call_count, list(market)
    # A four-ETF portfolio capped at 40% cannot spend a single cent by rounding each amount independently.
    app.number_input(key="current_capital").set_value(0.01).run()
    assert not app.exception and solve.call_count == calls and market == downloads
    assert app.session_state["current_budget"] == 0.01
    assert set(visible_amounts(app)) == set(TICKERS)
    assert sorted(visible_amounts(app).values()) == [Decimal("0.00")] * 3 + [Decimal("0.01")]
    pd.testing.assert_series_equal(app.session_state["current_result"]["weights"], original_weights)
    pd.testing.assert_series_equal(app.session_state["result"][2]["equity_curve"], original_curve)
    assert app.session_state["result"][2]["assumptions"]["initial_value"] == 18500.23

    run_tool(app, "backtest", capital=42000, feeBps=10, rebalance="buy_and_hold")
    assert app.number_input(key="current_capital").value == 0.01
    assert sum(visible_amounts(app).values()) == Decimal("0.01")


def test_analysis_is_explicit_retryable_and_keeps_each_budget_snapshot(market, monkeypatch, chat):
    answer = "The estimated plan spreads this budget across the four ETFs."
    ask = Mock(side_effect=[InsightError("The provider timed out."), answer, "Updated budget."])
    monkeypatch.setattr(ai_insights, "ask_insight", ask)
    app = open_app()
    app.number_input(key="current_capital").set_value(12345.67).run()
    app.button(key="current_allocation").click().run()
    ask.assert_not_called()
    amounts = visible_amounts(app)
    current = app.session_state["current_result"]
    assert set(amounts) == set(TICKERS) and sum(amounts.values()) == Decimal("12345.67")
    for ticker, weight in current["weights"].items():
        assert abs(float(amounts[ticker]) - 12345.67 * weight) < 0.010001

    failed = chat(app, preset="current")
    assert not failed["history"] and "timed out" in failed["error"] and ask.call_count == 1
    assert visible_amounts(app) == amounts
    prior = chat(app, preset="current")["history"][0]
    assert prior["answer"] == answer and ask.call_count == 2
    facts = ask.call_args.args[0]
    meta = current["metadata"]
    assert facts["capital"] == 12345.67 and facts["before_fees"] is True
    assert str(facts["as_of"]) == str(meta["estimation_end"])
    assert facts["profile"] == meta["risk_label"]
    assert {ticker: Decimal(str(cash)) for ticker, cash in facts["target_amounts"].items()} == amounts
    assert facts["weights_pct"] == pytest.approx((current["weights"] * 100).to_dict(), abs=0.00051)
    stock_share = 100 * current["weights"][["VTI", "VXUS"]].sum()
    assert facts["asset_mix_pct"] == pytest.approx({"stocks": stock_share, "bonds": 100 - stock_share}, abs=0.001)
    assert facts["model"] == pytest.approx({"expected_return_annual_pct": current["expected_return_annual"] * 100,
                                           "volatility_annual_pct": current["volatility_annual"] * 100}, abs=0.001)
    app.run()
    assert ask.call_count == 2 and chat_view(app)["history"] == [prior]
    app.number_input(key="current_capital").set_value(12500.01).run()
    assert not app.exception and ask.call_count == 2 and chat_view(app)["history"] == [prior]
    assert sum(visible_amounts(app).values()) == Decimal("12500.01")
    after = chat(app, preset="current")["history"]
    assert after[0] == prior and after[0]["modules"][0]["facts"]["capital"] == 12345.67
    assert after[1]["modules"][0]["facts"]["capital"] == 12500.01


def test_new_market_estimate_and_profile_get_new_analysis_while_previous_turns_persist(market, monkeypatch, chat):
    earlier = "Analysis of the earlier price estimate."
    later = "Analysis of the updated price estimate."
    ask = Mock(side_effect=[earlier, later, "Conservative plan."])
    monkeypatch.setattr(ai_insights, "ask_insight", ask)
    app = open_app()
    app.button(key="current_allocation").click().run()
    first = chat(app, preset="current")["history"][0]
    assert first["answer"] == earlier
    previous_volatility = app.session_state["current_result"]["volatility_annual"]
    load = data.load_prices

    def newer_closes(tickers, start, end):
        prices = load(tickers, start, end)
        prices.at[prices.index[-1], "VTI"] *= 0.80
        return prices

    monkeypatch.setattr(data, "load_prices", newer_closes)
    st.cache_data.clear()
    app.button(key="current_allocation").click().run()
    assert not app.exception and app.session_state["current_result"]["volatility_annual"] != previous_volatility
    assert ask.call_count == 1 and chat_view(app)["history"] == [first]
    second = chat(app, preset="current")["history"][1]
    assert later == second["answer"] and ask.call_count == 2
    assert second["modules"][0]["facts"]["model"] != first["modules"][0]["facts"]["model"]
    app.button(key="preset_conservative").click().run()
    assert not app.exception and chat_view(app)["history"] == [first, second] and "current_result" not in app.session_state
    assert chat(app, preset="current")["error"] and ask.call_count == 2
    app.button(key="current_allocation").click().run()
    assert ask.call_count == 2 and chat_view(app)["history"] == [first, second]
    assert app.session_state["current_result"]["metadata"]["risk_band"] == "conservative"
    third = chat(app, preset="current")["history"][2]
    assert third["modules"][0]["facts"]["profile"] == "Conservative"
