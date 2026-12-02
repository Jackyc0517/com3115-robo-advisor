"""Exercise the floating assistant through its Streamlit trigger with offline market data."""
import json
from unittest.mock import Mock

import pandas as pd
import pytest
from streamlit.components.v2.bidi_component.main import _make_trigger_id

import ai_insights
from config import END_EXCLUSIVE, START
from selection_context import selection_facts
from test_app import component, market, open_app


@pytest.fixture
def assistant(monkeypatch):
    responder = Mock()
    monkeypatch.setattr(ai_insights, "ask_insight", responder)
    return responder


def ask(app, question="Explain my portfolio.", **selection):
    panel = component(app, "desk_assistant")
    tools = {}
    if "result" in app.session_state:
        tools = {"activeTool": "", "firstBand": app.session_state["result"][0]["band"], "secondBand": ""}
    payload = {"question": question, "contextKey": json.loads(panel.proto.json)["contextKey"],
               "studyTools": tools, **selection}
    widgets = app._tree.get_widget_states()
    widgets.widgets.add(id=panel.proto.id, json_value="{}")
    widgets.widgets.add(id=_make_trigger_id(panel.proto.id, "events"),
                        json_trigger_value=json.dumps([{"event": "submit", "value": payload}]))
    return app._run(widget_state=widgets)


def visible_answers(app):
    return [turn["answer"] for turn in app.session_state["insight_history"]]


def test_explain_results_and_ask_a_follow_up(market, assistant):
    summary = "This study compares the Balanced portfolio with equal weight."
    follow_up = "Drawdown measures the decline from a previous peak."
    assistant.side_effect = [summary, follow_up]
    app = open_app()
    assistant.assert_not_called()

    ask(app)
    assert not app.exception and summary in visible_answers(app)
    facts, first_question, history = assistant.call_args.args
    _, _, backtest = app.session_state["result"]
    assert facts["active_historical_portfolio"]["band"] == "balanced"
    assert facts["equal_weight_benchmark"]["total_return_pct"] == pytest.approx(
        backtest["benchmark_metrics"]["total_return"] * 100, abs=1e-6
    )
    assert first_question and history == []

    conservative = facts["same_window_alternatives"]["conservative"]
    assert conservative["change_from_active_pp"]["total_return"] == pytest.approx(
        conservative["total_return_pct"] - facts["active_historical_portfolio"]["total_return_pct"], abs=2e-6
    )
    question = "What does maximum drawdown mean?"
    ask(app, question)
    assert not app.exception and follow_up in visible_answers(app)
    assert assistant.call_count == 2
    _, second_question, history = assistant.call_args.args
    assert second_question == question
    assert history == [(first_question, summary)]
    assert market == [(START, END_EXCLUSIVE)]


def test_comparison_explains_two_alternatives_without_applying_either(market, assistant):
    assistant.return_value = "The historical weights differ across these two profiles."
    app = open_app()
    app.button(key="preset_balanced").click().run()
    profile, allocation, backtest = app.session_state["result"]
    original_weights = allocation["weights"].copy()
    original_curve = backtest["equity_curve"].copy()

    workspace = json.loads(component(app, "study_workspace").proto.json)
    profiles = {item["band"]: item for item in workspace["profiles"]}
    comparison = {"activeTool": "comparison", "firstBand": "conservative", "secondBand": "growth"}
    assistant.assert_not_called()
    ask(app, studyTools=comparison)
    assert not app.exception and assistant.return_value in visible_answers(app)
    facts, _, history = assistant.call_args.args
    assert facts["active_historical_portfolio"]["band"] == "balanced"
    assert history == []
    preview = facts["preview"]
    assert preview["first"] == profiles["conservative"]
    assert preview["second"] == profiles["growth"]
    assert preview["second_minus_first_pp"]["total_return"] == pytest.approx(
        profiles["growth"]["total_return_pct"] - profiles["conservative"]["total_return_pct"], abs=2e-6
    )
    assert app.session_state["applied_profile"] == profile
    after_profile, after_allocation, after_test = app.session_state["result"]
    assert after_profile == profile
    pd.testing.assert_series_equal(after_allocation["weights"], original_weights)
    pd.testing.assert_series_equal(after_test["equity_curve"], original_curve)

    ask(app, "Explain this selection.", tab="Overview", regions=["comparison"], studyTools=comparison)
    assert assistant.call_args.args[0]["selected_sections"]["comparison"] == preview
    ask(app, studyTools={**comparison, "activeTool": ""})
    assert "preview" not in assistant.call_args.args[0]
    assert market == [(START, END_EXCLUSIVE)]


@pytest.mark.parametrize(("first", "second"), [
    ("balanced", ""), ("growth", "growth"), ("unknown", "growth"),
])
def test_incomplete_or_invalid_client_comparison_does_not_attach_figures(market, assistant, first, second):
    assistant.return_value = "Here are the results for the active profile."
    app = open_app()
    ask(app, studyTools={"activeTool": "comparison", "firstBand": first, "secondBand": second})
    assert not app.exception and assistant.return_value in visible_answers(app)
    facts = assistant.call_args.args[0]
    assert "preview" not in facts and facts["active_historical_portfolio"]["band"] == "balanced"


def test_switching_active_profile_removes_the_previous_explanation(market, assistant):
    old_answer = "This explanation concerns the Balanced study."
    new_answer = "This explanation concerns the Aggressive study."
    assistant.side_effect = [old_answer, new_answer]
    app = open_app()
    ask(app)
    assert not app.exception and old_answer in visible_answers(app)

    app.button(key="preset_aggressive").click().run()
    assert not app.exception and old_answer not in visible_answers(app)
    assert assistant.call_count == 1
    ask(app)
    assert not app.exception
    assert old_answer not in visible_answers(app) and new_answer in visible_answers(app)
    facts, _, history = assistant.call_args.args
    assert facts["active_historical_portfolio"]["band"] == "aggressive"
    assert history == []


def test_ai_outage_preserves_the_historical_comparison(market, assistant):
    assistant.side_effect = ai_insights.InsightError("The AI service timed out. Please try again.")
    app = open_app()
    before = json.loads(component(app, "study_workspace").proto.json)
    ask(app, studyTools={"activeTool": "comparison", "firstBand": "balanced", "secondBand": "conservative"})

    assert not app.exception and not visible_answers(app)
    assert "timed out" in app.session_state["insight_error"]
    assert app.session_state["result"][0]["band"] == "balanced"
    assert json.loads(component(app, "study_workspace").proto.json) == before


def test_brushing_a_chart_limits_the_dates_and_sends_only_the_visible_sections(market, assistant):
    assistant.return_value = "This interval covers the middle of the chart."
    app = open_app()
    ask(app, "What happened here?", tab="Overview", regions=["performance", "market_stats"],
        xRanges={"performance": [0.25, 0.55]})
    facts = assistant.call_args.args[0]
    assert list(facts["selected_sections"]) == ["performance"]
    chart = facts["selected_sections"]["performance"]["account_values"]
    full = app.session_state["result"][2]["equity_curve"]
    assert str(full.index[0].date()) < chart["from"] < chart["to"] < str(full.index[-1].date())
    window = full.loc[chart["from"]:chart["to"]]
    assert chart["series"]["Portfolio"]["last_close"] == round(window.iloc[-1], 2)
    assert "same_window_alternatives" not in facts


def test_current_tab_uses_its_actual_calculation_and_market_tab_uses_prices(market, assistant):
    assistant.return_value = "Here are the displayed figures."
    app = open_app()
    ask(app, tab="Current allocation", regions=["current_holdings"])
    assert "not been calculated" in assistant.call_args.args[0]["selected_sections"]["current_holdings"]["status"]
    app.button(key="current_allocation").click().run()
    ask(app, tab="Current allocation", regions=["current_holdings"])
    assert sum(assistant.call_args.args[0]["selected_sections"]["current_holdings"]["weights_pct"].values()) == pytest.approx(100, abs=.01)
    ask(app, tab="Market data", regions=["market_chart"], xRanges={"market_chart": [0.1, 0.2]})
    window = assistant.call_args.args[0]["selected_sections"]["market_chart"]["adjusted_close"]
    assert set(window["series"]) == {"VTI", "VXUS", "IEF", "SHY"}


@pytest.mark.parametrize(("tab", "native", "other"), [
    ("Market data", "market_chart", "current_holdings"),
    ("Current allocation", "current_holdings", "market_chart"),
])
def test_global_study_tools_follow_the_visible_window_on_each_tab(market, assistant, tab, native, other):
    assistant.return_value = "Here are the figures for the visible sections."
    app = open_app()
    comparison = {"activeTool": "comparison", "firstBand": "conservative", "secondBand": "growth"}
    ask(app, tab=tab, studyTools=comparison, regions=[native, other, "comparison", "assumptions"])
    blocks = assistant.call_args.args[0]["selected_sections"]
    assert set(blocks) == {native, "comparison"}
    assert (blocks["comparison"]["first"]["band"], blocks["comparison"]["second"]["band"]) == ("conservative", "growth")

    ask(app, tab=tab, studyTools={**comparison, "secondBand": ""}, regions=["comparison"])
    assert set(assistant.call_args.args[0]["selected_sections"]["comparison"]) == {"status"}
    ask(app, tab=tab, studyTools={**comparison, "activeTool": "model_estimates"})
    blocks = assistant.call_args.args[0]["selected_sections"]
    assert native in blocks and other not in blocks and "comparison" not in blocks
    assert blocks["model_estimates"]["risk_aversion"] == app.session_state["result"][0]["risk_aversion"]

    ask(app, tab=tab, studyTools={**comparison, "activeTool": ""}, regions=["comparison", "model_estimates"])
    blocks = assistant.call_args.args[0]["selected_sections"]
    assert native in blocks and other not in blocks
    assert {"comparison", "model_estimates", "assumptions"}.isdisjoint(blocks)
    assert not app.exception


def test_selected_initial_weights_include_starting_capital_and_value_after_entry_costs(market, assistant):
    assistant.return_value = "The initial purchase cost reduces the amount invested."
    app = open_app()
    ask(app, tab="Overview", regions=["holdings"])
    holdings = assistant.call_args.args[0]["selected_sections"]["holdings"]
    backtest = app.session_state["result"][2]
    assert holdings["currency"] == "USD"
    assert holdings["starting_capital"] == backtest["assumptions"]["initial_value"]
    assert holdings["transaction_cost_bps"] == backtest["assumptions"]["transaction_cost_bps"]
    assert holdings["initial_holdings_value"] == pytest.approx(backtest["equity_curve"].iloc[0], abs=.005)
    assert holdings["initial_holdings_value"] < holdings["starting_capital"]


def test_portrait_selection_shares_only_the_derived_signals_and_the_displayed_portrait():
    state = {"profile_portrait": {"choices": ("private selection",), "status": "ready",
                                  "facts": {"risk_band": "Balanced"}, "message": "Example portrait."}}
    facts, scope = selection_facts({"tab": "Overview", "regions": ["learning_portrait"]}, state)
    assert scope == "Learning portrait"
    assert facts["selected_sections"]["learning_portrait"] == {
        "risk_band": "Balanced", "displayed_portrait": "Example portrait."
    }


def test_image_only_question_pairs_each_image_with_its_own_dashboard_state(market, assistant):
    assistant.return_value = "The crops show two different study settings."
    app = open_app()
    context = json.loads(component(app, "desk_assistant").proto.json)["contextKey"]
    app.button(key="preset_aggressive").click().run()
    active = json.loads(component(app, "desk_assistant").proto.json)["contextKey"]
    crop = {"tab": "Overview", "regions": ["holdings"], "studyTools": {}}
    images = ["captured-before-change", "uploaded-image", "captured-after-change"]
    ask(app, "", images=images, imageSelections=[{**crop, "contextKey": context}, None, {**crop, "contextKey": active}])
    facts, question, _ = assistant.call_args.args
    assert question == "What do these images show?" and assistant.call_args.kwargs["images"] == images
    first, upload, last = facts["image_selections"]
    assert first["image_number"] == 1 and "snapshot" in first and "selected_sections" not in first
    assert upload == {"image_number": 2, "source": "Attached image"}
    assert last["image_number"] == 3
    allocation = last["selected_sections"]["holdings"]
    assert allocation["initial_weights_pct"] == (app.session_state["result"][1]["weights"] * 100).round(6).to_dict()
    assert "opening_holdings_by_etf" in allocation
