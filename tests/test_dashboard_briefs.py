"""Verify that the historical and ETF briefs use the figures on their own tabs."""
import json
from math import sqrt
from unittest.mock import Mock

import pytest

import ai_insights
from config import BACKTEST_SETTINGS
from data import ANNUALIZATION
from test_app import component, market, open_app
from test_ai_image_inputs import data_url, image_bytes
from test_study_actions import run_tool
from workbench_widget import chat, chat_view


def test_new_historical_review_uses_new_costs_and_preserves_the_old_turn(market, monkeypatch, chat):
    provider = Mock(return_value="The historical comparison includes fees.")
    monkeypatch.setattr(ai_insights, "ask_insight", provider)
    app = open_app()
    provider.assert_not_called()
    first = chat(app, preset="overview")["history"][0]
    facts, _, history = provider.call_args.args
    historical = app.session_state["result"][2]
    assert not app.exception and history == []
    assert facts["active_historical_portfolio"]["band"] == "balanced"
    assert facts["backtest_dates"] == [str(historical["equity_curve"].index[i].date()) for i in (0, -1)]
    assert facts["equal_weight_benchmark"]["total_return_pct"] == pytest.approx(
        historical["benchmark_metrics"]["total_return"] * 100, abs=1e-6)
    assert facts["ending_values_usd"]["portfolio"] == round(historical["equity_curve"].iloc[-1], 2)
    assert "current_result" not in app.session_state
    run_tool(app, "backtest", capital=7890, feeBps=24, rebalance="buy_and_hold")
    assert provider.call_count == 1
    assert chat_view(app)["history"] == [first]
    second = chat(app, preset="overview")["history"][1]
    execution = provider.call_args.args[0]["execution"]
    assert execution["initial_value"] == 7890 and execution["transaction_cost_bps"] == 24
    assert first["modules"] != second["modules"] and "performance" in [m["region"] for m in first["modules"]]


def test_market_review_tracks_the_etf_and_keeps_selected_snapshots_for_followups(market, monkeypatch, chat):
    provider = Mock(side_effect=["Overview answer.", "IEF answer.", "SHY answer.", "Follow-up."])
    monkeypatch.setattr(ai_insights, "ask_insight", provider)
    app = open_app()
    overview = chat(app, preset="overview")["history"][0]
    app.selectbox(key="market_focus").select("IEF").run()
    assert provider.call_count == 1
    ief = chat(app, preset="market")["history"][1]
    facts, _, history = provider.call_args.args
    close = app.session_state["historical"]["IEF"]
    draws = 1 - close / close.cummax()
    assert facts["ticker"] == "IEF" and "capital" not in facts and history == [(overview["question"], overview["answer"])]
    assert facts["window"] == [str(close.index[i].date()) for i in (0, -1)]
    assert facts["close_change_pct"] == pytest.approx((close.iloc[-1] / close.iloc[0] - 1) * 100, abs=.0001)
    assert facts["annualized_volatility_pct"] == pytest.approx(close.pct_change().std() * sqrt(ANNUALIZATION) * 100, abs=.0001)
    assert facts["max_drawdown_pct"] == pytest.approx(draws.max() * 100, abs=.0001)
    assert facts["drawdown_trough"] == str(draws.idxmax().date())
    app.selectbox(key="market_focus").select("SHY").run()
    assert provider.call_count == 2
    assert [t["answer"] for t in chat_view(app)["history"]] == ["Overview answer.", "IEF answer."]
    shy = chat(app, preset="market")["history"][2]
    assert provider.call_args.args[0]["ticker"] == "SHY"
    assert ief["modules"][0]["facts"]["ticker"] == "IEF" and shy["modules"][0]["facts"]["ticker"] == "SHY"
    picked = chat(app, question="Return to the ETF from my earlier selection.", tab="Market data", modules=ief["modules"])
    section = provider.call_args.args[0]["attached_modules"][0]["facts"]
    assert not picked["error"] and section["ticker"] == "IEF"
    assert not app.exception and len(market) == 1


def test_saved_current_crop_keeps_its_original_budget_context(market, monkeypatch, chat):
    provider = Mock(return_value="This image shows the original plan.")
    monkeypatch.setattr(ai_insights, "ask_insight", provider)
    app = open_app()
    app.button(key="current_allocation").click().run()
    before = json.loads(component(app, "desk_assistant").proto.json)
    assert before["currentPlanKey"][0] == BACKTEST_SETTINGS["initial_value"]
    crop = {"contextKey": before["contextKey"], "currentPlanKey": before["currentPlanKey"],
            "tab": "Current allocation", "regions": ["current_holdings"], "studyTools": {}}
    app.number_input(key="current_capital").set_value(25000).run()
    url = data_url(image_bytes())
    saved = chat(app, question="Explain the original plan.", images=[url], imageSelections=[crop])
    image = provider.call_args.args[0]["image_selections"][0]
    assert "Earlier" in image["snapshot"] and "selected_sections" not in image
    assert saved["history"][0]["images"] == [url] and saved["history"][0]["imageSelections"] == [image]


def test_saved_etf_crop_never_uses_the_newly_selected_ticker(market, monkeypatch, chat):
    provider = Mock(return_value="The captured ETF is VTI.")
    monkeypatch.setattr(ai_insights, "ask_insight", provider)
    app = open_app()
    view = json.loads(component(app, "desk_assistant").proto.json)
    etf = next(item for item in view["regionCatalog"] if item["region"] == "market_focus_panel")
    assert etf["facts"]["ticker"] == "VTI"
    crop = {"contextKey": view["contextKey"], "tab": etf["tab"], "regions": [etf["region"]],
            "moduleVersions": {etf["region"]: etf["version"]}}
    app.selectbox(key="market_focus").select("IEF").run()
    chat(app, question="Read this ETF snapshot.", images=[data_url(image_bytes())], imageSelections=[crop])
    image = provider.call_args.args[0]["image_selections"][0]
    assert "Earlier" in image["snapshot"] and "selected_sections" not in image
