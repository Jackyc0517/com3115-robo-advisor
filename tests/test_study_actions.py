"""Run study tools through their Streamlit events with deterministic historical data."""
import json
from uuid import uuid4

import pandas as pd
import pytest
from streamlit.components.v2.bidi_component.main import _make_trigger_id

from backtest import run_backtest
from config import BACKTEST_SETTINGS, END_EXCLUSIVE, START, TEST_END, TEST_START
from test_app import component, fill_answers, market, open_app, open_profile, settle_dialog_close


def run_tool(app, action, **fields):
    panel = component(app, "study_workspace")
    view = json.loads(panel.proto.json)
    request = {"contextKey": view["contextKey"], "studyRevision": view["studyRevision"],
               "requestId": str(uuid4()), "action": action, **fields}
    widgets = app._tree.get_widget_states()
    widgets.widgets.add(id=panel.proto.id, json_value="{}")
    widgets.widgets.add(id=_make_trigger_id(panel.proto.id, "events"),
                        json_trigger_value=json.dumps([{"event": "run", "value": request}]))
    app._run(widget_state=widgets)
    assert not app.exception
    return json.loads(component(app, "study_workspace").proto.json)


def test_run_backtest_updates_chart_holdings_benchmark_and_profiles(market):
    app = open_app()
    original_profile, original_allocation, _ = app.session_state["result"]
    fields = {"capital": 23456.78, "feeBps": 2.5, "rebalance": "daily"}
    expected_settings = {**BACKTEST_SETTINGS, "initial_value": fields["capital"],
                         "transaction_cost_bps": fields["feeBps"], "rebalance": "daily"}
    dates = app.session_state["historical"].loc[TEST_START:TEST_END]
    expected = run_backtest(dates, original_allocation["weights"], expected_settings)
    view = run_tool(app, "backtest", **fields)
    profile, allocation, result = app.session_state["result"]
    assert profile == original_profile and view["studyRevision"] == 1
    pd.testing.assert_series_equal(allocation["weights"], original_allocation["weights"])
    for field in ("equity_curve", "benchmark_equity_curve"):
        pd.testing.assert_series_equal(result[field], expected[field])
    for _, _, preset in app.session_state["tool_presets"].values():
        assert all(preset["assumptions"][k] == v for k, v in expected_settings.items())
        pd.testing.assert_series_equal(preset["benchmark_equity_curve"], expected["benchmark_equity_curve"])
    assert view["backtestSettings"] == {**fields, "currency": "USD"}
    assert "23,456.78" in view["comparisonCaption"]
    html = " ".join(node.proto.body for node in app.tabs[0].get("html"))
    assert "Edit capital" in html and "USD 23,456.78" in html
    for weight in allocation["weights"]:
        assert f"${expected['equity_curve'].iloc[0] * weight:,.2f}" in html
    stale = run_tool(app, "backtest", **{**fields, "capital": 99}, studyRevision=0)
    assert "changed" in stale["actionResult"]["error"] and stale["backtestSettings"] == view["backtestSettings"]
    invalid = run_tool(app, "backtest", **{**fields, "capital": 0})
    assert invalid["actionResult"]["error"] and invalid["studyRevision"] == 1
    app.button(key="preset_aggressive").click().run()
    assert app.session_state["result"][2]["assumptions"]["initial_value"] == fields["capital"]
    open_profile(app)
    fill_answers(app, "c")
    app.button(key="apply_profile").click().run()
    settle_dialog_close(app)
    assert app.session_state["result"][2]["assumptions"]["rebalance"] == "daily"
    assert app.session_state["result"][0]["score"] > 0
    assert BACKTEST_SETTINGS["initial_value"] == 10000
    assert market == [(START, END_EXCLUSIVE)]


def test_model_runs_against_original_estimation_window_without_applying_it(market):
    app = open_app()
    profile, allocation, backtest = app.session_state["result"]
    capped = run_tool(app, "model", riskAversion=5, maxWeightPct=25)
    scenario = capped["modelScenario"]
    assert not capped["actionResult"].get("error")
    assert all(value == pytest.approx(25) for value in scenario["weightsPct"].values())
    assert capped["modelBaseline"]["weightsPct"] != scenario["weightsPct"]
    assert capped["modelBaseline"]["volatilityPct"] != scenario["volatilityPct"]
    invalid = run_tool(app, "model", riskAversion=1, maxWeightPct=20)
    assert invalid["actionResult"]["error"] and invalid["modelScenario"] == scenario
    after_profile, after_allocation, after_backtest = app.session_state["result"]
    assert after_profile == profile
    pd.testing.assert_series_equal(after_allocation["weights"], allocation["weights"])
    pd.testing.assert_series_equal(after_backtest["equity_curve"], backtest["equity_curve"])
    app.button(key="preset_conservative").click().run()
    assert json.loads(component(app, "study_workspace").proto.json)["modelScenario"] is None
    assert market == [(START, END_EXCLUSIVE)]
