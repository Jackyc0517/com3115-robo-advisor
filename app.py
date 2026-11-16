"""C: minimal startup shell, not a working investment advisor."""
import streamlit as st
from config import TICKERS, START, END_EXCLUSIVE, CURRENCY

st.set_page_config(page_title="COM3115 Robo-Advisor", layout="wide")
st.title("COM3115 Robo-Advisor")
st.warning("開發骨架：數據下載、風險評分、MPT 及回測尚未實作。此頁不提供投資建議或績效結果。")
st.caption("建議設定，仍需小組確認；沒有下載數據或執行模型。")
st.write("資產：" + ", ".join(TICKERS))
st.write(f"資料要求：{START} 至 {END_EXCLUSIVE}（結束日期不包含當日）；幣別：{CURRENCY}")
st.selectbox("風險類別（介面示意，尚未有問卷評分）", ["保守", "平衡", "進取"])
st.button("計算配置（尚未實作）", disabled=True)
a, b, c = st.tabs(["A：數據與回測", "B：風險與配置", "C：介面與整合"])
with a:
    st.write("Jacky：實作 data.py 的 load_prices，以及 backtest.py 的 run_backtest。先完成真實價格下載及品質檢查，再處理 EDA 與回測。")
with b:
    st.write("實作 risk.py 的 score_risk，以及 optimizer.py 的 optimize_portfolio。不得將全期間資料傳入樣本外評估的估計步驟。")
with c:
    st.write("本頁僅供確認應用程式能啟動。之後接入 A/B 函式、問卷、圖表及錯誤提示；不可將示例資料冒充真實結果。")
st.info("執行說明見 START_HERE.txt；AI 協助紀錄見 AI_USAGE.md。")
