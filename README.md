# COM3115 Robo-Advisor

An educational Streamlit dashboard for ETF portfolio allocation. It opens with a Balanced example; an optional questionnaire lets the user apply a different risk profile. The app shows the resulting allocation and historical performance against an equal-weight benchmark. It does not execute trades or provide investment advice.

## Quick start

From the repository root (macOS/Linux; verified on Python 3.13.9):

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open the local URL printed by Streamlit. The dashboard and report runner need network access to Yahoo Finance. The automated tests use offline fixtures:

```sh
python -m pytest -q -W error
```

### Portfolio workbench

The workbench starts at 40% of the window. Drag its top edge up or down to resize it. Your browser remembers the height as a share of the window. Double-click the divider to restore 40%. With keyboard focus on the divider, use the arrow keys to adjust it or **Enter** to reset it. The dashboard above scrolls independently. On desktop the left third contains a collapsible rail of three study tools. Select an icon to use its controls alongside the rail. The right side holds the conversation. On a phone, use **Tools** and **Chat** to switch panes. The workbench header can also temporarily expand or collapse the entire workbench.

Open **Model settings** in the workbench header to choose DeepSeek, OpenAI, Anthropic or a custom endpoint. Select **OpenAI compatible** or **Anthropic Messages**, enter the API base URL and supply its key. The assistant loads the endpoint's model list automatically. Choose a model and click **Save for session**. Gateways without a model list also accept a manually entered model ID. The chat and questionnaire portrait both use the saved model. The key stays in server session memory after submission. **Use server default** restores the original configuration.

Public endpoints use HTTPS. When the dashboard is bound to a loopback address, a local model server such as `http://127.0.0.1:11434/v1` can also be selected, with an optional API key. For a server-provided DeepSeek default, set `DEEPSEEK_API_KEY` before starting Streamlit and optionally set `DEEPSEEK_MODEL`. With this default, the assistant works without any setup in the browser. Without a configured model, the questionnaire still calculates a risk score, and portfolio allocation, backtesting and the comparison tools remain available. AI explanations and learning portraits require a reachable model.

On Windows, the local launcher also accepts an external configuration file:

```powershell
.\scripts\start_dashboard.ps1 -ConfigFile 'C:\path\to\Deepseek.env'
```

The launcher opens a local server at `http://127.0.0.1:8501`. It also accepts `LLM_API_KEY` and `LLM_MODEL` when `LLM_BASE_URL` points to the official DeepSeek HTTPS endpoint. Keep the file outside the repository.

Hold a dashboard module briefly. When it lifts, drag it into the conversation. To select a group, keep holding in place until multi-select opens. Click or tap a module to mark it, and tap it again to deselect it. The checkmark in its upper-right corner reflects your selection. You can switch dashboard tabs to include modules from other pages. Buttons and form fields keep their usual actions. With a keyboard, focus a module and press **Space** to select it. Choose **Add** or drag the group into the conversation. Press **Interpret** to read the selected modules together, or type a specific question. Each attachment keeps the figures displayed when you chose it, including its risk profile or budget where applicable.

Use **＋ → Capture area** to crop part of a chart or table. Repeat to capture other regions, paste images or choose **Add images**. You can preview and remove individual attachments and send up to six PNG, JPEG or WebP images per message with an image-capable model.

The **Tools** pane includes three interactive studies. **Risk profiles** compares two profiles under the same assumptions. **Backtest** changes starting capital, fees and rebalancing and updates the dashboard and benchmark together. **Edit capital** next to Asset allocation opens the same form. **Allocation model** tests how changing risk aversion and the maximum ETF weight affects weights, estimated return and volatility. Scenario results stay in the tool. The three **Page analysis** shortcuts send the historical comparison, the selected ETF or the calculated current allocation directly to chat.

In **Overview → Compare an ETF**, choose **GLD** (gold), **TIP** (inflation-protected US Treasuries) or **VNQ** (US real estate equities). The dashboard immediately compares the original four ETFs and the five-ETF portfolio. Read the returns at the top, compare the two daily value curves, and see the opening weight and dollar amount for each ETF side by side. Toggle **Show equal-weight benchmarks** to add each portfolio's benchmark. Choose **Original four ETFs** to return to the original study.

Both portfolios use the selected risk profile, starting capital, trading fees, rebalancing schedule and trading dates. Weights use data through 2022, 2023 is reserved, and performance uses 2024–2025. A candidate missing an original trading date is ineligible. The optimizer can assign the extra ETF zero weight. The comparison answers a retrospective question. It does not demonstrate that the ETF could have been selected before the test period.

The selection carries across tabs. **Market data** includes the extra ticker in its charts, statistics and recent closes and opens its ETF snapshot. **Current allocation** estimates fresh weights for the selected universe using the most recent three-year window and the investment budget. Previously loaded recent closes and current estimates refresh when the universe changes.

The comparison runs without a model. **Configure AI for analysis** opens model settings. With a model configured, **Suggest an ETF with AI** proposes a candidate for review, and **Explain this comparison** sends the completed comparison to chat.

Chat replies can contain Markdown, tables, attached images and interactive Apache ECharts line, bar and pie charts. Choose **Edit with AI** on a chart and describe a change to receive a revised chart in a new reply. A follow-up button sends the suggested question immediately.

**New chat** starts a separate conversation. Open **History** between **New chat** and **Model settings** to return to an earlier conversation, including its module snapshots, images and charts. For each new question the server reads the three most recent exchanges and a rolling summary of older turns. Preferences stated directly in chat, such as “I prefer tables for comparisons,” can carry over to future chats. The local SQLite database uses FTS5 for retrieval and defaults to `outputs/workbench-memory.sqlite3`. Set `COM3115_CHAT_DB` to use another path. A browser-local identifier connects this browser profile and site address to its conversations. Clearing site data removes that link.

In the questionnaire, **Generate my AI learning portrait** requests a short interpretation and a learning suggestion on submission. The request shares the risk band, three broad indicators and a learning topic. Individual questionnaire answers stay in the session. A failed portrait can be retried without reapplying the profile.

## Demonstration

1. In **Overview**, compare the Balanced example with equal weight. Choose **Edit capital**, set a budget and run the backtest. Open **Model** to test how a different ETF cap changes the estimated weights.
2. Choose **Create my portfolio**, answer the eight questions and select **Apply profile**. The allocation and historical results update to match the selected profile. Cancel, Esc or the close button discards an unsubmitted draft. A failed recalculation does not replace the applied portfolio.
3. In **Market data**, inspect adjusted closes, their source and retrieval time, and the estimation-period statistics and correlations. **Check recent closes** loads recent daily closes separately.
4. In **Current allocation**, enter **Investment capital (USD)** and select **Calculate current weights** for a three-year estimate through the previous New York calendar day. Target amounts split the budget to the cent before fees. The budget follows the historical starting capital until you edit it here. Subsequent edits update the amounts immediately and leave the backtest untouched. A change of risk profile requires a new weight estimate.

Historical prices load on first visit and market-data downloads may be cached for one hour. If the historical download fails, retry it from Overview; the questionnaire, recent prices and current allocation remain accessible. Recent prices and current estimates are not live quotes or evidence of intraday execution.

## Code map and interfaces

| Owner | Files | Responsibility |
| --- | --- | --- |
| A | `data.py`, `backtest.py` | Download and validate adjusted daily prices, compute exploratory statistics and evaluate supplied weights out of sample. |
| B | `risk.py`, `optimizer.py` | Score questionnaire answers and calculate long-only Markowitz allocations. |
| C | `app.py`, `study_notes.py`, `dashboard.css`, `dashboard_motion.js`, `.streamlit/` | Run the dashboard and animate tab, metric and chart changes. The design seed and its three SHA-256 selections are recorded in `.finesse/log.json`. |
| C | `study_workspace.py`, `study_component/`, `portfolio_comparison.py`, `dashboard_components.py` | Prepare historical profile comparisons, register the browser components and display the three analysis tools. |
| C | `comparison_controls.py`, `asset_experiment.py`, `overview_comparison.py`, `asset_experiment_ai.py` | Share the selected ETF across tabs, compare both historical portfolios using the same assumptions and connect the result to chat. |
| C | `floating_assistant.py`, `assistant_component/`, `selection_context.py`, `ai_insights.py`, `profile_portrait.py` | Mount the workbench, capture module and image selections, render rich answers and generate questionnaire learning portraits. |
| C | `workbench_chat.py`, `chat_memory.py` | Save conversations, retrieve relevant memories, summarize older turns and validate editable chart definitions. |
| C | `assistant_settings.py`, `ai_providers.py` | Manage session credentials, model discovery and the selected provider connection. |
| C | `page_analysis.py`, `current_allocation.py` | Build each page's analysis inputs, retain module snapshots and translate current portfolio weights into a USD budget. |
| Shared | `config.py`, `requirements.txt`, `tests/` | Study dates, assets, execution settings, dependencies and regression tests. |
| Reporting | `scripts/run_part_b.py`, `STUDY_FINDINGS.md` | Export the five risk-band results and explain the historical comparison. |

- `load_prices(tickers, start, end)` uses an exclusive end date and returns a DataFrame of finite positive adjusted prices with unique ticker columns and a sorted, unique, timezone-naive trading-date index. Source and adjustment details are recorded in its metadata; failed downloads do not fall back to fabricated prices.
- `score_risk(answers)` accepts question IDs mapped to option values. Its result supplies the optimiser's risk policy.
- `optimize_portfolio(estimation_prices, risk_profile)` returns ticker-labelled weights, annual return and volatility estimates, and estimation metadata. Infeasible inputs or solutions produce explicit errors.
- `run_backtest(test_prices, weights, settings)` aligns weights by ticker and returns portfolio and benchmark curves, returns, metrics and execution assumptions. Values use decimal fractions internally; the UI formats percentages.

## Historical study and reproducibility

The study uses Yahoo Finance adjusted daily closes for VTI, VXUS, IEF and SHY (USD). It uses 2015–2022 for estimation and EDA, reserves 2023 without tuning, and evaluates the weights on 2024–2025 prices. The model is long-only and fully invested, with a default 40% cap per asset. The default backtest starts with USD 10,000 at the first test close and follows buy-and-hold with a 10 basis point trading fee. The equal-weight benchmark follows the same execution rules. Backtest settings apply across profiles for the current session. Annualisation uses 252 trading periods and the Sharpe ratio uses a zero risk-free rate. Adjusted returns are used without adding dividends again. See `config.py` and `backtest.py` for details.

To regenerate the five profiles' `allocations.csv`, `metrics.csv` and `run_metadata.json`:

```sh
python -m scripts.run_part_b --output outputs/part_b
```

See [Study findings](STUDY_FINDINGS.md) for the reported comparisons and the archived CSVs referenced there. A fresh run fetches data again; a provider revision can change the results. The risk score is educational, historical results do not establish future performance, and the dashboard uses classical mean–variance optimisation rather than training a regression model or plotting a full efficient frontier.

## Course handoff

- Confirm with the lecturer whether adjusted daily closes and the chosen classical MPT approach satisfy the course's market-data and analytics expectations. The prototype does not supply live quotes, intraday signals or trade execution.
- Keep the technical report, regulatory analysis and live-demo preparation separate from this run guide. Verify that the assessor can access the repository.
- AI assistance was used to draft the Part C dashboard, interface tests and technical documentation, and to reorganise the repository. Follow the course's declaration format for the full record of assistance.
