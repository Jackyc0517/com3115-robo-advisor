"""C: minimal startup shell, not a working investment advisor."""
import streamlit as st
from config import TICKERS, START, END_EXCLUSIVE, CURRENCY

st.set_page_config(page_title="COM3115 Robo-Advisor", layout="wide")
st.title("COM3115 Robo-Advisor")
st.warning("Development scaffold: data acquisition, risk scoring, MPT and backtesting are not implemented. No investment advice or performance results are provided.")
st.caption("Proposed settings, subject to team agreement. No data has been downloaded and no model has been run.")
st.write("Assets: " + ", ".join(TICKERS))
st.write(f"Requested data: {START} to {END_EXCLUSIVE} (end date exclusive); currency: {CURRENCY}")
st.selectbox("Risk category (UI preview only; questionnaire scoring pending)", ["Conservative", "Balanced", "Aggressive"])
st.button("Calculate allocation (not implemented)", disabled=True)
a, b, c = st.tabs(["A: Data and backtesting", "B: Risk and allocation", "C: UI and integration"])
with a:
    st.write("Jacky: implement load_prices in data.py and run_backtest in backtest.py. Validate real price data before EDA and backtesting.")
with b:
    st.write("Implement score_risk in risk.py and optimize_portfolio in optimizer.py. Use estimation-period data only when evaluating out-of-sample performance.")
with c:
    st.write("This page verifies startup only. Connect A/B functions, the questionnaire, charts and error handling later. Never present demonstration data as real results.")
st.info("See START_HERE.txt for setup and AI_USAGE.md for the AI assistance record.")
