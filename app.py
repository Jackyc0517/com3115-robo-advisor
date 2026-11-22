"""Streamlit dashboard for the COM3115 team portfolio study."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

import data
from backtest import run_backtest
from config import CURRENCY, END_EXCLUSIVE, ESTIMATION_END, START, TEST_END, TEST_START, TICKERS
from optimizer import optimize_portfolio
from risk import DISCLAIMER, QUESTIONNAIRE, score_risk
from run_part_b import SETTINGS


@st.cache_data(ttl=3600, show_spinner=False)
def market_prices(tickers, start, end):
    return data.load_prices(tickers, start, end)


def date_range(frame):
    return f"{frame.index.min():%d %b %Y} – {frame.index.max():%d %b %Y}"


def clear_result():
    st.session_state.pop("result", None)


def calculate(answers, prices):
    estimation = prices.loc[:ESTIMATION_END]
    held_out = prices.loc[TEST_START:TEST_END]
    if len(estimation) < 3 or len(held_out) < 3:
        raise ValueError("Both the estimation and backtest windows need at least three trading dates.")
    profile = score_risk(answers)
    allocation = optimize_portfolio(estimation, profile)
    backtest = run_backtest(held_out, allocation["weights"], SETTINGS)
    return profile, allocation, backtest


def questionnaire():
    st.subheader("Risk questionnaire")
    st.caption(DISCLAIMER)
    columns = st.columns(2)
    answers = {}
    for i, question in enumerate(QUESTIONNAIRE):
        labels = {option["value"]: option["label"] for option in question["options"]}
        with columns[i % 2]:
            answers[question["id"]] = st.selectbox(
                question["text"], list(labels), index=None, format_func=labels.__getitem__,
                key=question["id"], placeholder="Choose an answer", on_change=clear_result,
            )
    missing = [q["text"] for q in QUESTIONNAIRE if answers[q["id"]] is None]
    st.caption(f"{len(answers) - len(missing)} of {len(answers)} answered")
    if st.button("Calculate allocation", type="primary"):
        clear_result()
        if missing:
            st.warning("Please answer: " + " · ".join(missing))
            return
        try:
            with st.spinner("Loading daily prices and calculating your portfolio…"):
                prices = market_prices(TICKERS, START, END_EXCLUSIVE)
                st.session_state.historical = prices
                st.session_state.result = calculate(answers, prices)
        except (ValueError, RuntimeError, TypeError) as error:
            st.error(f"Could not calculate the portfolio. {error}. Check the data and try again.")


def allocation_view(profile, allocation):
    st.subheader(profile["label"] + " allocation")
    score, expected, volatility = st.columns(3)
    score.metric("Risk score", f"{profile['score']} / {profile['max_score']}")
    expected.metric("Estimated annual return", f"{allocation['expected_return_annual']:.2%}")
    volatility.metric("Estimated annual volatility", f"{allocation['volatility_annual']:.2%}")
    weights = allocation["weights"].mul(100).rename("Allocation (%)").to_frame()
    st.dataframe(weights, column_config={"Allocation (%)": st.column_config.ProgressColumn(
        "Allocation (%)", min_value=0, max_value=100, format="%.2f%%")}, width="stretch")
    meta = allocation["metadata"]
    st.caption(f"Estimated from {meta['estimation_start']} to {meta['estimation_end']} "
               f"using {meta['n_observations']:,} returns. Expected return is a historical model estimate.")
    with st.expander("How the allocation is calculated"):
        st.write(f"The questionnaire maps your score to a risk-aversion coefficient of "
                 f"{profile['risk_aversion']:g}. The Markowitz model balances estimated return "
                 f"against variance using this coefficient. Each fund is capped at "
                 f"{profile['max_weight']:.0%}; weights sum to 100%.")
        st.write(meta["expected_return_basis"])


def backtest_view(result):
    curve = pd.DataFrame({"Risk-based portfolio": result["equity_curve"],
                          "Equal-weight benchmark": result["benchmark_equity_curve"]})
    st.subheader("Historical backtest")
    settings = result["assumptions"]
    st.caption(f"{date_range(curve)} · Starting capital {CURRENCY} {settings['initial_value']:,.0f} · "
               f"Buy and hold · {settings['transaction_cost_bps']:g} bps per traded dollar")
    st.line_chart(curve, y_label=f"Portfolio value ({CURRENCY})")
    rows = []
    for label, field, fmt in [
        ("Total return", "total_return", ".2%"), ("Annualised growth", "cagr", ".2%"),
        ("Annualised volatility", "annualized_volatility", ".2%"),
        ("Sharpe ratio", "sharpe_ratio", ".2f"), ("Maximum drawdown (loss)", "max_drawdown", ".2%"),
    ]:
        rows.append({"Metric": label,
                     "Risk-based portfolio": format(result["metrics"][field], fmt),
                     "Equal-weight benchmark": format(result["benchmark_metrics"][field], fmt)})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("Both portfolios use the same trading dates and costs. "
               "The test window follows estimation; the intervening validation period is reserved.")


def market_view():
    st.subheader("Historical market data")
    st.caption(f"{', '.join(TICKERS)} · Adjusted daily closes · {CURRENCY}")
    if "historical" not in st.session_state and st.button("Load historical prices"):
        try:
            st.session_state.historical = market_prices(TICKERS, START, END_EXCLUSIVE)
        except (ValueError, RuntimeError) as error:
            st.error(f"Historical data unavailable. {error}. Try loading again.")
    if "historical" in st.session_state:
        prices = st.session_state.historical
        st.write(f"{len(prices):,} trading dates · {date_range(prices)}")
        st.caption(f"{prices.attrs['provider']} · Retrieved {prices.attrs['retrieved_at']}")
        st.line_chart(prices, y_label=f"Adjusted close ({CURRENCY})")
        with st.expander("Estimation-period exploratory analysis"):
            estimation = prices.loc[:ESTIMATION_END]
            if len(estimation) >= 3:
                summary = data.summarize_prices(estimation)
                st.write(f"{date_range(estimation)} · Annualised daily-return statistics")
                stats = summary["descriptive_stats"][["annualized_mean", "annualized_volatility"]]
                st.dataframe(stats.mul(100).rename(columns={
                    "annualized_mean": "Mean return (%)", "annualized_volatility": "Volatility (%)",
                }).round(2), width="stretch")
                st.write("Daily return correlations")
                st.dataframe(summary["correlation"].round(3), width="stretch")
            else:
                st.info("Insufficient observations for estimation-period statistics.")
    st.subheader("Latest daily closes")
    st.caption("Recent completed trading dates, displayed separately from the historical study. "
               "Updates use daily data, cached for up to one hour.")
    if st.button("Check recent closes"):
        today = datetime.now(timezone.utc).date()
        try:
            recent = market_prices(TICKERS, (today - timedelta(days=21)).isoformat(), today.isoformat())
            st.session_state.recent = recent
        except (ValueError, RuntimeError) as error:
            st.session_state.pop("recent", None)
            st.error(f"Recent data unavailable. {error}. Try again.")
    if "recent" in st.session_state:
        recent = st.session_state.recent
        st.caption(f"Latest available trading date {recent.index[-1]:%d %b %Y} · "
                   f"{recent.attrs['provider']} · Retrieved {recent.attrs['retrieved_at']}")
        st.dataframe(recent.tail(5).sort_index(ascending=False).round(2), width="stretch")


st.set_page_config(page_title="COM3115 Robo-Advisor", layout="wide")
st.title("COM3115 Robo-Advisor")
portfolio_tab, market_tab = st.tabs(["Portfolio study", "Market data"])
with portfolio_tab:
    questionnaire()
    if "result" in st.session_state:
        profile, allocation, backtest = st.session_state.result
        allocation_view(profile, allocation)
        backtest_view(backtest)
with market_tab:
    market_view()
