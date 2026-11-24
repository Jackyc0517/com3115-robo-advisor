"""Portfolio dashboard and optional risk-profile editor for the COM3115 study."""
from datetime import timedelta
from html import escape
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import data
from backtest import run_backtest
from config import (BACKTEST_SETTINGS, CURRENCY, END_EXCLUSIVE, ESTIMATION_END,
                    START, TEST_END, TEST_START, TICKERS)
from optimizer import optimize_portfolio
from risk import BANDS, DISCLAIMER, QUESTIONNAIRE, score_risk
from study_notes import explain_backtest, explain_eda


EXAMPLE = next(band for band in BANDS if band["band"] == "balanced")
RISK_PRESETS = ("conservative", "balanced", "aggressive")
ASSET_NAMES = {
    "VTI": "US equities", "VXUS": "International equities",
    "IEF": "7–10 year Treasuries", "SHY": "1–3 year Treasuries",
}
ASSET_COLORS = {"VTI": "#315EAC", "VXUS": "#994968", "IEF": "#487961", "SHY": "#A26724"}
PORTFOLIO = "Portfolio"
BENCHMARK = "Equal weight"


@st.cache_data(ttl=3600, show_spinner=False)
def market_prices(tickers, start, end):
    return data.load_prices(tickers, start, end)


def date_range(frame):
    return f"{frame.index.min():%d %b %Y} – {frame.index.max():%d %b %Y}"


def calculate(profile, prices):
    estimation = prices.loc[:ESTIMATION_END]
    test = prices.loc[TEST_START:TEST_END]
    if len(estimation) < 3 or len(test) < 3:
        raise ValueError("Both study windows need at least three trading dates.")
    allocation = optimize_portfolio(estimation, profile)
    return profile, allocation, run_backtest(test, allocation["weights"], BACKTEST_SETTINGS)


def open_editor():
    applied = st.session_state.get("applied_answers", {})
    for question in QUESTIONNAIRE:
        key = question["id"]
        st.session_state[key] = applied.get(key)
    st.session_state.profile_open = True


def close_editor():
    st.session_state.profile_open = False


def apply_profile(profile, answers):
    if "historical" in st.session_state:
        st.session_state.result = calculate(profile, st.session_state.historical)
    st.session_state.update(applied_profile=profile, applied_answers=answers, profile_open=False)
    st.session_state.pop("current_result", None)


def risk_presets():
    st.caption("Choose a risk level directly, or use the optional questionnaire. Presets are not personal advice.")
    applied = st.session_state.get("applied_profile", {})
    manual_band = applied.get("band") if not st.session_state.get("applied_answers") else None
    presets = [profile for profile in BANDS if profile["band"] in RISK_PRESETS]
    for column, profile in zip(st.columns(len(presets)), presets):
        band = profile["band"]
        if column.button(profile["label"], key=f"preset_{band}", width="stretch",
                         type="primary" if manual_band == band else "secondary"):
            try:
                apply_profile(profile, {})
            except (ValueError, RuntimeError, TypeError) as error:
                st.error(f"Could not apply this profile. {error}")
            else:
                st.rerun()


@st.dialog("Your risk profile", width="large", on_dismiss=close_editor)
def edit_profile():
    st.caption(DISCLAIMER)
    answers = {}
    for i in range(0, len(QUESTIONNAIRE), 2):
        for column, question in zip(st.columns(2), QUESTIONNAIRE[i:i + 2]):
            labels = {option["value"]: option["label"] for option in question["options"]}
            answers[question["id"]] = column.selectbox(
                question["text"], list(labels), index=None, format_func=labels.__getitem__,
                key=question["id"], placeholder="Choose an answer",
            )
    missing = [q["text"] for q in QUESTIONNAIRE if answers[q["id"]] is None]
    st.caption(f"{len(answers) - len(missing)} of {len(answers)} answered")
    actions = st.columns(2)
    if actions[0].button("Apply profile", key="apply_profile", type="primary", width="stretch"):
        if missing:
            st.warning("Please answer: " + " · ".join(missing))
        else:
            try:
                apply_profile(score_risk(answers), answers)
            except (ValueError, RuntimeError, TypeError) as error:
                st.error(f"Could not apply this profile. {error}")
            else:
                st.rerun()
    if actions[1].button("Cancel", key="cancel_profile", width="stretch"):
        close_editor()
        st.rerun()


def load_dashboard():
    try:
        with st.spinner("Preparing the historical portfolio study…"):
            prices = market_prices(TICKERS, START, END_EXCLUSIVE)
            result = calculate(st.session_state.get("applied_profile", EXAMPLE), prices)
            st.session_state.update(historical=prices, result=result)
    except (ValueError, RuntimeError, TypeError) as error:
        st.session_state.historical_error = str(error)
    else:
        st.session_state.pop("historical_error", None)


def portfolio_chart(backtest):
    curves = pd.DataFrame({PORTFOLIO: backtest["equity_curve"],
                           BENCHMARK: backtest["benchmark_equity_curve"]})
    points = curves.rename_axis("Date").reset_index().melt(
        id_vars="Date", var_name="Strategy", value_name="Value")
    strategies = [PORTFOLIO, BENCHMARK]
    chart = alt.Chart(points).mark_line(strokeWidth=2.8, clip=True).encode(
        x=alt.X("Date:T", title=None, axis=alt.Axis(format="%b %y", tickCount=5, grid=False)),
        y=alt.Y("Value:Q", title=None, scale=alt.Scale(zero=False),
                axis=alt.Axis(format="$,.0f", tickCount=5)),
        color=alt.Color("Strategy:N", scale=alt.Scale(domain=strategies, range=["#315eac", "#487961"]),
                        legend=alt.Legend(title=None, orient="bottom", direction="horizontal")),
        strokeDash=alt.StrokeDash("Strategy:N", scale=alt.Scale(domain=strategies, range=[[1, 0], [7, 4]]),
                                  legend=None),
        tooltip=[alt.Tooltip("Date:T", format="%d %b %Y"), "Strategy:N",
                 alt.Tooltip("Value:Q", title=f"Value ({CURRENCY})", format="$,.2f")],
    ).properties(height=250).configure(background="transparent", font="Josefin Sans").configure_view(stroke=None).configure_axis(
        labelColor="#505c6b", gridColor="#bec9d8", tickColor="#a2adbe", domain=False
    ).configure_legend(labelColor="#2f3848", labelFontSize=12, symbolStrokeWidth=3)
    st.altair_chart(chart, theme=None, width="stretch")


def show_holdings(allocation):
    weights = allocation["weights"].reindex(TICKERS)
    shares = weights.rename_axis("ETF").reset_index(name="Weight")
    shares["Asset"] = shares["ETF"].map(ASSET_NAMES)
    shares["Display order"] = range(len(shares))
    arc = alt.Chart(shares[shares["Weight"] > 0]).mark_arc(
        innerRadius=63, outerRadius=106, padAngle=0.016,
        stroke="#FFFFFF", strokeWidth=1.5,
        description="ETF allocation by portfolio weight",
    ).encode(
        theta=alt.Theta("Weight:Q", stack=True),
        color=alt.Color("ETF:N", scale=alt.Scale(domain=list(TICKERS),
                        range=[ASSET_COLORS[ticker] for ticker in TICKERS]), legend=None),
        order=alt.Order("Display order:Q"),
        tooltip=["ETF:N", "Asset:N", alt.Tooltip("Weight:Q", format=".1%")],
    )
    center = alt.Chart(pd.DataFrame({"anchor": [0]}))
    total = center.mark_text(fontSize=30, fontWeight="bold", color="#172B45", dy=-8).encode(
        text=alt.value(f"{weights.sum():.0%}"))
    label = center.mark_text(fontSize=11, fontWeight="bold", color="#415774", dy=17).encode(
        text=alt.value("ALLOCATED"))
    chart = (arc + total + label).properties(height=226).configure(
        background="transparent").configure_view(stroke=None)
    with st.container(horizontal_alignment="center"):
        st.altair_chart(chart, theme=None, width=226)
    items = []
    for ticker, weight in weights.items():
        color = ASSET_COLORS[ticker]
        items.append(f'<div class="holding-line"><i aria-hidden="true" style="background:{color}"></i>'
                     f'<span class="holding-name"><b>{escape(ticker)}</b>'
                     f'<small>{escape(ASSET_NAMES[ticker])}</small></span>'
                     f'<strong class="holding-weight">{weight:.1%}</strong></div>')
    st.html('<div class="holdings">' + "".join(items) + '</div>')


def study_view(profile, allocation, backtest):
    personal = bool(st.session_state.get("applied_answers"))
    source = portfolio_source()
    st.html(f'<header class="study-title"><h1>Portfolio desk</h1>'
            f'<p><b>{source} portfolio</b>'
            f'<span class="arrow">→</span>{escape(profile["label"])}'
            + (f' · Score {profile["score"]}/{profile["max_score"]}' if personal else '')
            + '</p></header>')
    metrics = backtest["metrics"]
    cols = st.columns(3)
    cols[0].metric("Historical total return", f"{metrics['total_return']:.2%}")
    cols[1].metric("Equal-weight return", f"{backtest['benchmark_metrics']['total_return']:.2%}")
    cols[2].metric("Maximum drawdown", f"{metrics['max_drawdown']:.2%}")
    left, right = st.columns([3, 2], gap="medium")
    with left.container(key="performance"):
        st.subheader("Portfolio performance")
        st.caption(f"{date_range(backtest['equity_curve'])} · "
                   f"{CURRENCY} {backtest['assumptions']['initial_value']:,.0f} invested")
        portfolio_chart(backtest)
    with right.container(key="holdings"):
        st.subheader("Asset allocation")
        st.caption(f"Initial backtest weights · {len(allocation['weights'])} ETFs")
        show_holdings(allocation)
    st.write(explain_backtest(backtest))
    with st.expander("Backtest metrics and assumptions"):
        rows = []
        for label, field, fmt in [
            ("Total return", "total_return", ".2%"), ("Annualised growth", "cagr", ".2%"),
            ("Annualised volatility", "annualized_volatility", ".2%"),
            ("Sharpe ratio", "sharpe_ratio", ".2f"), ("Maximum drawdown", "max_drawdown", ".2%"),
        ]:
            rows.append({"Metric": label, PORTFOLIO: format(metrics[field], fmt),
                         BENCHMARK: format(backtest["benchmark_metrics"][field], fmt)})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(f"Both strategies buy and hold, paying {backtest['assumptions']['transaction_cost_bps']:g} "
                   "bps per traded dollar. The backtest uses the held-out period after the reserved validation year.")
    with st.expander("Model estimates and allocation method"):
        meta = allocation["metadata"]
        st.write(f"Estimated annual return: {allocation['expected_return_annual']:.2%}. "
                 f"Estimated annual volatility: {allocation['volatility_annual']:.2%}.")
        st.write(f"The Markowitz model balances expected return and variance with a risk-aversion "
                 f"coefficient of {profile['risk_aversion']:g} and a {profile['max_weight']:.0%} cap per ETF.")
        st.caption(f"Estimated on {meta['n_observations']:,} returns from {meta['estimation_start']} "
                   f"to {meta['estimation_end']}. {meta['expected_return_basis'].capitalize()}.")


def market_view(prices):
    st.subheader("Market data")
    st.caption(f"{date_range(prices)} · {len(prices):,} trading dates · "
               f"{prices.attrs['provider']} · Retrieved {prices.attrs['retrieved_at']}")
    st.line_chart(prices, y_label=f"Adjusted close ({CURRENCY})")
    with st.expander("Estimation-period exploratory analysis"):
        estimation = prices.loc[:ESTIMATION_END]
        summary = data.summarize_prices(estimation)
        st.write(f"{date_range(estimation)} · Annualised daily-return statistics")
        st.write(explain_eda(summary))
        stats = summary["descriptive_stats"][["annualized_mean", "annualized_volatility"]]
        st.dataframe(stats.mul(100).rename(columns={
            "annualized_mean": "Mean return (%)", "annualized_volatility": "Volatility (%)",
        }).round(2), width="stretch")
        st.write("Daily return correlations")
        st.dataframe(summary["correlation"].round(3), width="stretch")


def recent_view():
    st.subheader("Recent daily closes")
    st.caption("Completed US trading sessions, not live quotes. Check again for newer closes. "
               "Download requests may use data cached for up to one hour.")
    if st.button("Check recent closes", key="recent_prices"):
        today = pd.Timestamp.now(tz="America/New_York").date()
        try:
            st.session_state.recent = market_prices(
                TICKERS, (today - timedelta(days=21)).isoformat(), today.isoformat())
        except (ValueError, RuntimeError) as error:
            st.session_state.pop("recent", None)
            st.error(f"Recent data unavailable. {error}")
    if "recent" in st.session_state:
        recent = st.session_state.recent
        st.caption(f"Latest available close: {recent.index[-1]:%d %b %Y} · "
                   f"{recent.attrs['provider']} · Retrieved {recent.attrs['retrieved_at']}")
        st.dataframe(recent.tail(5).sort_index(ascending=False).round(2), width="stretch")


def portfolio_source():
    if st.session_state.get("applied_answers"):
        return "Your"
    return "Self-selected" if "applied_profile" in st.session_state else "Example"


def current_view(profile):
    st.subheader("Current allocation")
    source = portfolio_source()
    st.write(f'{"Personal" if source == "Your" else source} profile · {profile["label"]}')
    st.caption("Estimate weights from three years of adjusted daily closes through the previous US calendar day, "
               "not live prices. Recalculate to check for newer closes. The historical backtest stays fixed.")
    if st.button("Calculate current weights", key="current_allocation"):
        end = pd.Timestamp.now(tz="America/New_York").normalize()
        start = end - pd.DateOffset(years=3)
        try:
            with st.spinner("Updating prices and estimating weights…"):
                prices = market_prices(TICKERS, start.date().isoformat(), end.date().isoformat())
                current = optimize_portfolio(prices, profile)
                current["metadata"].update(provider=prices.attrs["provider"],
                                           retrieved_at=prices.attrs["retrieved_at"])
                st.session_state.current_result = current
        except (ValueError, RuntimeError) as error:
            st.session_state.pop("current_result", None)
            st.error(f"Could not estimate the current allocation. {error}")
    if "current_result" in st.session_state:
        current = st.session_state.current_result
        meta = current["metadata"]
        st.write(f"Latest close used · {meta['estimation_end']}")
        with st.container(key="current_holdings"):
            show_holdings(current)
        st.caption(f"Estimation window {meta['estimation_start']} to {meta['estimation_end']} · "
                   f"{meta['n_observations']:,} returns · {meta['provider']} · Retrieved {meta['retrieved_at']}")


st.set_page_config(page_title="COM3115 · Portfolio desk", layout="wide")
stylesheet = Path(__file__).with_name("dashboard.css").read_text(encoding="utf-8")
st.html(f"<style>{stylesheet}</style>")
with st.container(key="masthead"):
    brand, action = st.columns([3, 2], vertical_alignment="center")
    brand.html('<div class="wordmark"><span class="brand-icon" aria-hidden="true">↗</span>'
               '<strong>COM3115</strong><span class="brand-rule"></span>Robo-Advisor</div>')
action.button("Edit my profile" if st.session_state.get("applied_answers") else "Create my portfolio",
              key="open_profile", on_click=open_editor)
overview, market, current_tab = st.tabs(["Overview", "Market data", "Current allocation"])
with overview:
    risk_presets()
    if "result" not in st.session_state and "historical_error" not in st.session_state:
        load_dashboard()
    if "historical_error" in st.session_state:
        if st.button("Retry market data", key="retry_market"):
            load_dashboard()
        if "historical_error" in st.session_state:
            st.error(f"The historical study is unavailable. {st.session_state.historical_error}")
    if "result" in st.session_state:
        study_view(*st.session_state.result)
with market:
    if "historical" in st.session_state:
        market_view(st.session_state.historical)
    else:
        st.info("Historical data and exploratory analysis are unavailable. Retry from Overview.")
    recent_view()
with current_tab:
    current_view(st.session_state.get("applied_profile", EXAMPLE))
if st.session_state.get("profile_open", False):
    edit_profile()
