"""Offline UI contracts using synthetic prices and the real scoring and portfolio modules."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import data
import optimizer
from config import END_EXCLUSIVE, ESTIMATION_END, START, TEST_START
from risk import QUESTIONNAIRE


@pytest.fixture
def dashboard(monkeypatch):
    st.cache_data.clear()
    downloads = []

    def fake_load(tickers, start, end):
        downloads.append((start, end))
        dates = pd.bdate_range(start, end, inclusive="left")
        rng = np.random.default_rng(3115)
        sample = rng.normal(0.0002, 0.009, (len(dates), len(tickers)))
        prices = pd.DataFrame(100 * (1 + sample).cumprod(axis=0), index=dates, columns=tickers)
        prices.attrs.update(provider="Synthetic UI fixture", retrieved_at="2026-01-02T00:00:00Z")
        return prices

    monkeypatch.setattr(data, "load_prices", fake_load)
    app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30).run()
    assert not app.exception
    yield app, downloads
    st.cache_data.clear()


def button(app, label):
    return next(widget for widget in app.button if widget.label == label)


def answer(app, value):
    for q in QUESTIONNAIRE:
        app.selectbox(key=q["id"]).select(value)
    button(app, "Calculate allocation").click().run()


def test_questions_required_before_fetch(dashboard):
    app, downloads = dashboard
    button(app, "Calculate allocation").click().run()
    assert len(app.selectbox) == len(QUESTIONNAIRE)
    assert QUESTIONNAIRE[0]["text"] in app.warning[0].value
    assert not app.metric and not downloads and not app.exception


def test_allocation_and_held_out_results_update_without_refetch(dashboard):
    app, downloads = dashboard
    answer(app, "b")
    assert not app.exception
    profile, result, backtest = app.session_state["result"]
    assert profile["score"] == 16
    assert pd.Timestamp(result["metadata"]["estimation_end"]) <= pd.Timestamp(ESTIMATION_END)
    assert backtest["equity_curve"].index.min() >= pd.Timestamp(TEST_START)
    assert {m.label for m in app.metric} == {"Risk score", "Estimated annual return", "Estimated annual volatility"}
    assert any("Equal-weight benchmark" in table.value.columns for table in app.dataframe)
    app.selectbox(key="horizon").select("d").run()
    assert "result" not in app.session_state and not app.metric
    answer(app, "d")
    assert not app.exception and app.session_state["result"][0]["band"] == "aggressive"
    assert downloads == [(START, END_EXCLUSIVE)]


def test_download_error_allows_retry(dashboard, monkeypatch):
    app, _ = dashboard
    real_loader = data.load_prices

    def offline(*args):
        raise RuntimeError("provider offline")

    monkeypatch.setattr(data, "load_prices", offline)
    answer(app, "c")
    assert not app.exception and "provider offline" in app.error[0].value
    assert "result" not in app.session_state
    monkeypatch.setattr(data, "load_prices", real_loader)
    button(app, "Calculate allocation").click().run()
    assert not app.exception and app.metric


def test_failed_recalculation_clears_previous_results(dashboard, monkeypatch):
    app, _ = dashboard
    answer(app, "b")
    assert app.metric

    def fail(*args):
        raise optimizer.OptimizationError("solver unavailable")

    monkeypatch.setattr(optimizer, "optimize_portfolio", fail)
    button(app, "Calculate allocation").click().run()
    assert "solver unavailable" in app.error[0].value
    assert not app.exception and not app.metric and "result" not in app.session_state


def test_market_data_independent_of_questionnaire(dashboard):
    app, downloads = dashboard
    button(app, "Load historical prices").click().run()
    button(app, "Check recent closes").click().run()
    assert not app.exception and not app.metric
    assert downloads[0] == (START, END_EXCLUSIVE) and downloads[1] != downloads[0]
    assert any("Mean return (%)" in table.value.columns for table in app.dataframe)
    assert len(app.session_state["recent"]) < len(app.session_state["historical"])
