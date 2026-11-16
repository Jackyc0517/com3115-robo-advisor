"""Streamlit interface for the robo-advisor."""
import streamlit as st
from config import TICKERS, START, END_EXCLUSIVE, CURRENCY

st.set_page_config(page_title="COM3115 Robo-Advisor", layout="wide")
st.title("COM3115 Robo-Advisor")
st.warning("Data loading, risk scoring, portfolio optimisation and backtesting are not implemented yet. No investment advice or performance results are available.")
st.caption("Proposed settings. No data has been downloaded.")
st.write("Assets: " + ", ".join(TICKERS))
st.write(f"Period: {START} to {END_EXCLUSIVE} (end date exclusive)")
st.write(f"Currency: {CURRENCY}")
st.selectbox("Risk category (preview only)", ["Conservative", "Balanced", "Aggressive"])
st.button("Calculate allocation", disabled=True)

data_tab, portfolio_tab, results_tab = st.tabs(["Data", "Portfolio", "Results"])
with data_tab:
    st.info("Price data and exploratory analysis will appear here.")
with portfolio_tab:
    st.info("Risk assessment and portfolio weights will appear here.")
with results_tab:
    st.info("Backtest results and benchmark comparisons will appear here.")
