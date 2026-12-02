"""Exercise the portfolio dashboard offline with real risk and backtest calculations."""
import json
import sys
from functools import partial
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.components.v2.component_manager import BidiComponentManager
from streamlit.testing.v1 import AppTest

import data
import optimizer
from config import END_EXCLUSIVE, ESTIMATION_END, START, TEST_END, TEST_START, TICKERS
from portfolio_comparison import profile_facts
from risk import BANDS, QUESTIONNAIRE


# AppTest 1.51 mocks the runtime's v2 registry. Use the real registry for component events.
_test_components = BidiComponentManager()


@pytest.fixture
def market(monkeypatch):
    """Deterministic daily prices for both the historical study and recent-data view."""
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr("streamlit.testing.v1.app_test.MagicMock",
                        partial(MagicMock, bidi_component_registry=_test_components))
    st.cache_data.clear()
    downloads = []

    def load_sample(tickers, start, end):
        downloads.append((start, end))
        dates = pd.bdate_range(start, end, inclusive="left")
        rng = np.random.default_rng(3115)
        sample = rng.normal(0.0002, 0.009, (len(dates), len(tickers)))
        prices = pd.DataFrame(100 * (1 + sample).cumprod(axis=0), index=dates, columns=tickers)
        prices.attrs.update(provider="Synthetic UI fixture", retrieved_at="2026-01-02T00:00:00Z")
        return prices

    monkeypatch.setattr(data, "load_prices", load_sample)
    yield downloads
    st.cache_data.clear()


def open_app():
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=30).run()
    assert not app.exception
    return app


def component(root, key):
    return next(node for node in root.get("bidi_component") if node.proto.id.endswith(f"-{key}"))


def open_profile(app):
    app.button(key="open_profile").click().run()
    assert not app.exception and len(app.get("dialog")) == 1
    return app.get("dialog")[0]


def fill_answers(app, value):
    for question in QUESTIONNAIRE:
        app.selectbox(key=question["id"]).select(value)


def settle_dialog_close(app):
    # Streamlit 1.51's AppTest retains the closed dialog in its event tree.
    # Start the follow-up run without resending widgets the server has removed.
    assert not app.exception and not app.session_state["profile_open"]
    app._run()
    assert not app.exception and not app.get("dialog")


def test_home_runs_balanced_example_without_asking_for_answers(market):
    app = open_app()
    assert not app.get("dialog")
    assert {q["id"] for q in QUESTIONNAIRE}.isdisjoint(box.key for box in app.selectbox)
    overview = app.tabs[0]
    content = " ".join(node.proto.body for node in overview.get("html"))
    assert "Example portfolio" in content and "Balanced" in content
    assert all(ticker in content for ticker in TICKERS)
    assert overview.get("arrow_vega_lite_chart")
    assert component(app, "study_workspace")
    assert all(not any(node.proto.id.endswith("-study_workspace") for node in tab.get("bidi_component"))
               for tab in app.tabs)
    profile, allocation, backtest = app.session_state["result"]
    assert any(f"USD {backtest['assumptions']['initial_value']:,.0f} starting capital" in caption.value
               for caption in overview.caption)
    assert profile["band"] == "balanced" and "score" not in profile
    assert list(allocation["weights"].index) == list(TICKERS)
    assert np.isclose(allocation["weights"].sum(), 1)
    assert pd.Timestamp(allocation["metadata"]["estimation_end"]) <= pd.Timestamp(ESTIMATION_END)
    dates = backtest["equity_curve"].index
    assert pd.Timestamp(TEST_START) <= dates.min() < dates.max() <= pd.Timestamp(TEST_END)
    pd.testing.assert_index_equal(dates, backtest["benchmark_equity_curve"].index)
    assert market == [(START, END_EXCLUSIVE)]


def test_study_workspace_receives_profiles_and_metrics_from_the_same_historical_study(market):
    app = open_app()
    data = json.loads(component(app, "study_workspace").proto.json)
    assert data["activeBand"] == "balanced"
    _, allocation, backtest = app.session_state["result"]
    notes = " ".join(data["modelNotes"])
    assert data["contextKey"] and "Markowitz" in notes
    assert f"{allocation['expected_return_annual']:.2%}" in notes
    assert f"{backtest['assumptions']['transaction_cost_bps']:g} bps" in data["assumptions"]
    dates = backtest["equity_curve"].index
    assert f"{dates[0]:%Y-%m-%d} to {dates[-1]:%Y-%m-%d}" in data["comparisonCaption"]
    profiles = {item["band"]: item for item in data["profiles"]}
    assert set(profiles) == {band["band"] for band in BANDS}
    assert profiles["balanced"] == profile_facts(app.session_state["result"])
    for item in profiles.values():
        weights = item["initial_weights_pct"]
        assert set(weights) == set(TICKERS) and sum(weights.values()) == pytest.approx(100, abs=1e-5)

    by_label = {row["label"]: row for row in data["metrics"]}
    assert by_label["Total return"]["portfolio"] == f"{backtest['metrics']['total_return']:.2%}"
    assert by_label["Total return"]["benchmark"] == f"{backtest['benchmark_metrics']['total_return']:.2%}"
    app.button(key="preset_aggressive").click().run()
    assert not app.exception
    changed = json.loads(component(app, "study_workspace").proto.json)
    assert changed["contextKey"] != data["contextKey"] and changed["activeBand"] == "aggressive"
    assert profiles["aggressive"] == profile_facts(app.session_state["result"])
    assert market == [(START, END_EXCLUSIVE)]


def test_risk_presets_apply_without_questionnaire(market):
    app = open_app()
    curves = []
    benchmark = app.session_state["result"][2]["benchmark_equity_curve"]
    choices = [("Conservative", "conservative"), ("Balanced", "balanced"), ("Aggressive", "aggressive")]
    for label, band in choices:
        button = app.button(key=f"preset_{band}")
        assert button.label == label
        button.click().run()
        assert not app.exception and not app.get("dialog")
        profile, allocation, backtest = app.session_state["result"]
        assert profile["band"] == band and "score" not in profile
        assert "Self-selected portfolio" in " ".join(n.proto.body for n in app.tabs[0].get("html"))
        assert app.session_state["applied_profile"] == profile
        assert np.isclose(allocation["weights"].sum(), 1)
        pd.testing.assert_series_equal(benchmark, backtest["benchmark_equity_curve"])
        curves.append(backtest["equity_curve"])
    assert not curves[0].equals(curves[-1])
    assert market == [(START, END_EXCLUSIVE)]


def test_historical_and_current_allocations_render_donuts(market):
    app = open_app()

    def check_donut(tab, weights):
        specs = [json.loads(node.proto.spec) for node in tab.get("arrow_vega_lite_chart")]
        donuts = [spec for spec in specs if spec.get("layer", [{}])[0].get("mark", {}).get("type") == "arc"]
        assert len(donuts) == 1
        arc, center, label = donuts[0]["layer"]
        assert 0 < arc["mark"]["innerRadius"] < arc["mark"]["outerRadius"]
        assert arc["encoding"]["theta"]["field"] == "Weight"
        assert center["encoding"]["text"]["value"] == f"{weights.sum():.0%}"
        assert label["encoding"]["text"]["value"] == "ALLOCATED"
        legend = " ".join(node.proto.body for node in tab.get("html"))
        assert all(ticker in legend and f"{weight:.1%}" in legend for ticker, weight in weights.items())

    check_donut(app.tabs[0], app.session_state["result"][1]["weights"])
    app.button(key="current_allocation").click().run()
    assert not app.exception
    check_donut(app.tabs[2], app.session_state["current_result"]["weights"])


def test_dashboard_keeps_estimation_independent_of_held_out_prices(market, monkeypatch):
    app = open_app()
    _, original_allocation, original_backtest = app.session_state["result"]
    original_eda = [table.value for table in app.tabs[1].dataframe]
    assert len(original_eda) == 2

    load_sample = data.load_prices

    def change_held_out_prices(tickers, start, end):
        prices = load_sample(tickers, start, end)
        prices.loc["2023", TICKERS[0]] *= 2
        test_dates = prices.loc[TEST_START:TEST_END].index
        prices.loc[test_dates, TICKERS[0]] *= np.linspace(1, 2, len(test_dates))
        return prices

    st.cache_data.clear()
    monkeypatch.setattr(data, "load_prices", change_held_out_prices)
    monkeypatch.setitem(sys.modules, "run_part_b", None)
    monkeypatch.setitem(sys.modules, "scripts.run_part_b", None)
    app = open_app()
    _, allocation, backtest = app.session_state["result"]
    pd.testing.assert_series_equal(original_allocation["weights"], allocation["weights"])
    updated_eda = [table.value for table in app.tabs[1].dataframe]
    assert len(updated_eda) == len(original_eda)
    for before, after in zip(original_eda, updated_eda):
        pd.testing.assert_frame_equal(before, after)
    dates = backtest["equity_curve"].index
    assert pd.Timestamp(TEST_START) <= dates.min() < dates.max() <= pd.Timestamp(TEST_END)
    assert not original_backtest["benchmark_equity_curve"].equals(backtest["benchmark_equity_curve"])


def test_cancel_discards_draft_and_keeps_example(market):
    app = open_app()
    dialog = open_profile(app)
    assert {b.key for b in dialog.selectbox} == {q["id"] for q in QUESTIONNAIRE}
    assert all(box.value is None for box in dialog.selectbox)
    fill_answers(app, "a")
    app.button(key="cancel_profile").click().run()
    settle_dialog_close(app)
    assert app.session_state["result"][0]["band"] == "balanced"
    assert all(box.value is None for box in open_profile(app).selectbox)
    assert market == [(START, END_EXCLUSIVE)]


def test_successful_apply_closes_dialog_and_restores_only_applied_answers(market):
    app = open_app()
    open_profile(app)
    fill_answers(app, "d")
    app.button(key="apply_profile").click().run()
    settle_dialog_close(app)
    profile, allocation, _ = app.session_state["result"]
    assert (profile["band"], profile["score"]) == ("aggressive", 32)
    assert any("Your portfolio" in node.proto.body and "Aggressive" in node.proto.body
               for node in app.tabs[0].get("html"))
    applied_weights = allocation["weights"].copy()
    assert all(box.value == "d" for box in open_profile(app).selectbox)
    app.selectbox(key="horizon").select("a")
    app.button(key="cancel_profile").click().run()
    settle_dialog_close(app)
    assert app.session_state["result"][0] == profile
    pd.testing.assert_series_equal(app.session_state["result"][1]["weights"], applied_weights)
    assert app.session_state["applied_answers"]["horizon"] == "d"
    assert all(box.value == "d" for box in open_profile(app).selectbox)
    assert market == [(START, END_EXCLUSIVE)]


def test_incomplete_submission_remains_in_dialog(market):
    app = open_app()
    open_profile(app)
    app.selectbox(key="horizon").select("a")
    app.button(key="apply_profile").click().run()
    assert not app.exception and app.get("dialog")
    assert app.warning or app.error
    assert app.session_state["result"][0]["band"] == "balanced"


def test_solver_failure_preserves_the_applied_portfolio(market, monkeypatch):
    app = open_app()
    open_profile(app)
    fill_answers(app, "b")
    app.button(key="apply_profile").click().run()
    settle_dialog_close(app)
    profile, allocation, backtest = app.session_state["result"]

    def fail(*args):
        raise optimizer.OptimizationError("solver unavailable")

    monkeypatch.setattr(optimizer, "optimize_portfolio", fail)
    open_profile(app)
    fill_answers(app, "d")
    app.button(key="apply_profile").click().run()
    assert not app.exception and any("solver unavailable" in msg.value for msg in app.error)
    saved_profile, saved_allocation, saved_backtest = app.session_state["result"]
    assert saved_profile == profile
    pd.testing.assert_series_equal(saved_allocation["weights"], allocation["weights"])
    pd.testing.assert_series_equal(saved_backtest["equity_curve"], backtest["equity_curve"])
    assert set(app.session_state["applied_answers"].values()) == {"b"}


def test_failed_initial_download_can_be_retried(market, monkeypatch):
    loader = data.load_prices

    def offline(*args):
        raise RuntimeError("provider offline")

    monkeypatch.setattr(data, "load_prices", offline)
    app = open_app()
    assert any("provider offline" in msg.value for msg in app.error)
    assert "result" not in app.session_state
    monkeypatch.setattr(data, "load_prices", loader)
    app.button(key="retry_market").click().run()
    assert not app.exception and not app.error
    assert app.session_state["result"][0]["band"] == "balanced"
    assert market == [(START, END_EXCLUSIVE)]


def test_recent_close_query_keeps_the_historical_study(market):
    app = open_app()
    study_curve = app.session_state["result"][2]["equity_curve"].copy()
    app.button(key="recent_prices").click().run()
    assert not app.exception and len(market) == 2
    assert market[0] == (START, END_EXCLUSIVE) and market[1] != market[0]
    pd.testing.assert_series_equal(app.session_state["result"][2]["equity_curve"], study_curve)


def test_historical_failure_does_not_block_recent_prices_or_personal_allocation(market, monkeypatch):
    loader = data.load_prices

    def without_historical(tickers, start, end):
        if (start, end) == (START, END_EXCLUSIVE):
            raise RuntimeError("historical data unavailable")
        return loader(tickers, start, end)

    monkeypatch.setattr(data, "load_prices", without_historical)
    app = open_app()
    assert any("historical data unavailable" in item.value for item in app.error)
    app.button(key="recent_prices").click().run()
    assert not app.exception and "recent" in app.session_state
    open_profile(app)
    fill_answers(app, "a")
    app.button(key="apply_profile").click().run()
    settle_dialog_close(app)
    app.button(key="current_allocation").click().run()
    assert not app.exception
    assert app.session_state["current_result"]["metadata"]["risk_band"] == "conservative"
    assert "result" not in app.session_state

    monkeypatch.setattr(data, "load_prices", loader)
    app.button(key="retry_market").click().run()
    assert not app.exception and not app.error
    assert app.session_state["result"][0]["band"] == "conservative"


def test_current_weights_use_recent_history_on_request_and_leave_backtest_intact(market):
    app = open_app()
    tab = next(tab for tab in app.tabs if tab.label == "Current allocation")
    assert "current_result" not in app.session_state and market == [(START, END_EXCLUSIVE)]
    _, allocation, backtest = app.session_state["result"]
    historical_weights = allocation["weights"].copy()
    historical_curve = backtest["equity_curve"].copy()

    before_click = pd.Timestamp.now(tz="America/New_York").date()
    tab.button(key="current_allocation").click().run()
    assert not app.exception and not app.error and len(market) == 2
    start, end = map(pd.Timestamp, market[1])
    assert start == end - pd.DateOffset(years=3)
    assert before_click <= end.date() <= pd.Timestamp.now(tz="America/New_York").date()
    # The loader returns business dates strictly before its exclusive upper bound.
    dates = pd.bdate_range(start, end, inclusive="left")
    current = app.session_state["current_result"]
    assert current["metadata"]["risk_band"] == "balanced"
    assert pd.Timestamp(current["metadata"]["estimation_end"]) == dates[-1]
    assert current["metadata"]["n_observations"] == len(dates) - 1
    assert list(current["weights"].index) == list(TICKERS)
    assert np.isclose(current["weights"].sum(), 1)
    tab = next(tab for tab in app.tabs if tab.label == "Current allocation")
    assert any(str(dates[-1].date()) in item.value for item in tab.markdown)
    holdings = " ".join(node.proto.body for node in tab.get("html"))
    assert all(ticker in holdings for ticker in TICKERS)
    _, saved_allocation, saved_backtest = app.session_state["result"]
    pd.testing.assert_series_equal(saved_allocation["weights"], historical_weights)
    pd.testing.assert_series_equal(saved_backtest["equity_curve"], historical_curve)


def test_current_weights_are_invalidated_only_after_new_profile_is_applied(market):
    app = open_app()
    app.button(key="current_allocation").click().run()
    old_weights = app.session_state["current_result"]["weights"].copy()

    open_profile(app)
    fill_answers(app, "a")
    app.button(key="cancel_profile").click().run()
    settle_dialog_close(app)
    pd.testing.assert_series_equal(app.session_state["current_result"]["weights"], old_weights)

    open_profile(app)
    fill_answers(app, "d")
    app.button(key="apply_profile").click().run()
    settle_dialog_close(app)
    assert app.session_state["result"][0]["band"] == "aggressive"
    assert "current_result" not in app.session_state
    app.button(key="current_allocation").click().run()
    assert not app.error and not app.exception
    assert app.session_state["current_result"]["metadata"]["risk_band"] == "aggressive"
