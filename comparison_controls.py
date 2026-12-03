"""Choose the portfolio universe once and keep the dashboard views in sync."""
from html import escape
from uuid import uuid4

import streamlit as st

from asset_experiment import CANDIDATES, run_asset_experiment
from asset_experiment_ai import suggest_asset_candidate
from config import BACKTEST_SETTINGS, END_EXCLUSIVE, START, TICKERS


def sync_comparison(state, choice, load_prices):
    revision = (choice, state.get("profile_revision", 0), state.get("study_revision", 0))
    if state.get("comparison_attempt") == revision:
        return
    old = (state.get("asset_experiment") or {}).get("ticker")
    error_message = None
    result = None
    if choice in CANDIDATES:
        try:
            with st.spinner(f"Comparing the original portfolio with {choice} added…"):
                candidate = load_prices((choice,), START, END_EXCLUSIVE)
                result, curves = run_asset_experiment(
                    state.historical, candidate, choice, state.result[0],
                    state.get("study_settings", BACKTEST_SETTINGS), include_curves=True,
                )
        except (RuntimeError, ValueError) as error:
            error_message = f"Could not compare {choice}. {error} Showing the original four ETFs."
    if result is None:
        for key in ("asset_experiment", "asset_experiment_prices", "asset_experiment_curves"):
            state.pop(key, None)
    else:
        prices = state.historical.assign(**{choice: candidate[choice]})
        prices.attrs["candidate_retrieved_at"] = candidate.attrs["retrieved_at"]
        state.update(asset_experiment={**result, "ticker": choice, "requestId": uuid4().hex},
                     asset_experiment_curves=curves, asset_experiment_prices=prices)
    if error_message:
        state.comparison_error = error_message
    else:
        state.pop("comparison_error", None)
    new = choice if result is not None else None
    if old != new:
        state.market_focus = new or TICKERS[0]
        for field, refresh in (("current_result", "refresh_current_universe"), ("recent", "refresh_recent_universe")):
            if state.pop(field, None) is not None:
                state[refresh] = True
    state.comparison_attempt = revision


def _choose(ticker):
    st.session_state.asset_universe_choice = ticker
    st.session_state.pop("asset_suggestion", None)


def _retry(load_prices, ticker):
    load_prices.clear((ticker,), START, END_EXCLUSIVE)
    st.session_state.pop("comparison_attempt", None)


def _suggest():
    state = st.session_state
    state.pop("asset_suggestion", None)
    state.pop("suggestion_error", None)
    question = state.get("etf_research_question", "").strip() or (
        "Which candidate introduces a different exposure to US and international equities and nominal US Treasuries?"
    )
    try:
        state.asset_suggestion = suggest_asset_candidate(question, CANDIDATES)
    except (RuntimeError, ValueError) as error:
        state.suggestion_error = str(error)


def render_universe_control(load_prices, ai_available):
    state = st.session_state
    with st.container(key="universe_comparison"):
        choices = ["Original", *CANDIDATES]
        if "asset_universe_choice" not in state and state.get("asset_experiment"):
            state.asset_universe_choice = state.asset_experiment["ticker"]
        choice = st.radio("Compare an ETF", choices, horizontal=True, key="asset_universe_choice",
                          format_func=lambda x: "Original four ETFs" if x == "Original" else x)
        sync_comparison(state, choice, load_prices)
        result = state.get("asset_experiment")
        if state.get("comparison_error"):
            st.error(state.comparison_error)
            st.button("Retry comparison", key="retry_comparison", on_click=_retry, args=(load_prices, choice))
        if result:
            candidate = result["candidate"]
            description = f"Original four vs. original + {candidate['ticker']} · {candidate['asset_class']}"
        else:
            description = "Select a fifth ETF to compare returns, drawdown and holdings."
        action = ""
        if not ai_available:
            action = '<button type="button" data-configure-experiment-ai>Configure AI for analysis</button>'
        elif result:
            action = (f'<button type="button" data-explain-asset-experiment="{escape(result["requestId"], quote=True)}">'
                      'Explain this comparison</button>')
        st.html(f'<div class="universe-status" aria-live="polite"><span>{escape(description)}</span>{action}</div>')
        if ai_available:
            with st.popover("Suggest an ETF with AI"):
                st.text_input("Research question (optional)", key="etf_research_question", max_chars=300,
                              placeholder="Explore inflation exposure")
                st.button("Suggest an ETF", key="request_etf_suggestion", on_click=_suggest)
                if state.get("suggestion_error"):
                    st.error(state.suggestion_error)
                proposal = state.get("asset_suggestion")
                if proposal:
                    st.write(proposal["reason"])
                    if proposal["ticker"]:
                        st.button("Compare " + proposal["ticker"], key="use_etf_suggestion",
                                  on_click=_choose, args=(proposal["ticker"],))
    return result
