"""Portfolio dashboard and optional risk-profile editor for the COM3115 study."""
from datetime import timedelta
from html import escape
from math import isfinite
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import data
from asset_experiment import CANDIDATES
from assistant_settings import ask_in_session, configure_provider, provider_view
from dashboard_components import mount_dashboard_motion
from floating_assistant import render_assistant
from profile_portrait import apply_portrait, portrait_consent, render_portrait
from selection_context import REGIONS, current_snapshot_key, image_selection_facts, region_data, selection_facts
from backtest import run_backtest
from config import (BACKTEST_SETTINGS, CURRENCY, END_EXCLUSIVE, ESTIMATION_END,
                    START, TEST_END, TEST_START, TICKERS)
from current_allocation import current_plan
from comparison_controls import render_universe_control
from overview_comparison import render_comparison_holdings, render_comparison_metrics, render_comparison_performance
from optimizer import optimize_portfolio
from page_analysis import dashboard_catalog, overview_facts, workbench_facts
from workbench_chat import handle_chat_event, workbench_view
from portfolio_comparison import comparison_facts, profile_facts
from study_workspace import model_summary, render_workspace, selected_comparison, workspace_data
from risk import BANDS, DISCLAIMER, QUESTIONNAIRE, score_risk
from study_notes import explain_backtest, explain_eda, market_brief_facts


EXAMPLE = next(band for band in BANDS if band["band"] == "balanced")
RISK_PRESETS = ("conservative", "balanced", "aggressive")
ASSET_NAMES = {
    "VTI": "US equities", "VXUS": "International equities",
    "IEF": "7–10 year Treasuries", "SHY": "1–3 year Treasuries",
}
DISPLAY_NAMES = {**ASSET_NAMES, **{ticker: asset["name"] for ticker, asset in CANDIDATES.items()}}
ASSET_COLORS = {"VTI": "#24624F", "VXUS": "#AB643E", "IEF": "#66829E", "SHY": "#B39B58",
               "GLD": "#89662F", "TIP": "#775683", "VNQ": "#276D79"}
PORTFOLIO = "Portfolio"
BENCHMARK = "Equal weight"


@st.cache_data(ttl=3600, show_spinner=False)
def market_prices(tickers, start, end):
    return data.load_prices(tickers, start, end)


def date_range(frame):
    return f"{frame.index.min():%d %b %Y} – {frame.index.max():%d %b %Y}"


def calculate(profile, prices, settings):
    estimation = prices.loc[:ESTIMATION_END]
    test = prices.loc[TEST_START:TEST_END]
    if len(estimation) < 3 or len(test) < 3:
        raise ValueError("Both study windows need at least three trading dates.")
    allocation = optimize_portfolio(estimation, profile)
    return profile, allocation, run_backtest(test, allocation["weights"], settings)


@st.cache_data(show_spinner=False, max_entries=8)
def study_presets(prices, settings):
    """Compare the five profiles under the same execution assumptions."""
    results = {}
    for band in BANDS:
        try:
            results[band["band"]] = calculate(band, prices, settings)
        except (ValueError, RuntimeError):
            # A failed alternative stays marked as unavailable in the comparison picker.
            continue
    return results


def insight_facts(result, preview, presets):
    profile, allocation, backtest = result
    benchmark = backtest["benchmark_metrics"]
    meta = allocation["metadata"]
    dates = backtest["equity_curve"].index
    metric_names = ("total_return", "max_drawdown", "annualized_volatility")
    scenarios = {}
    for band, alternative in presets.items():
        if band != profile["band"]:
            comparison = comparison_facts(result, alternative)
            scenarios[band] = {**comparison["second"], "change_from_active_pp": comparison["second_minus_first_pp"]}
    facts = {
        "active_historical_portfolio": profile_facts(result),
        "assets": ASSET_NAMES,
        "estimation_dates": [meta["estimation_start"], meta["estimation_end"]],
        "backtest_dates": [day.date().isoformat() for day in (dates[0], dates[-1])],
        "allocation_method": meta["method"],
        "max_weight_per_etf_pct": 100 * profile["max_weight"],
        "currency": CURRENCY,
        "execution": {key: backtest["assumptions"][key] for key in BACKTEST_SETTINGS},
        "equal_weight_benchmark": {
            key + "_pct": round(100 * benchmark[key], 6) for key in metric_names
        },
        "active_minus_benchmark_pp": {
            key: round(100 * (backtest["metrics"][key] - benchmark[key]), 6) for key in metric_names
        },
        "sharpe_ratio": {"active": backtest["metrics"]["sharpe_ratio"],
                         "equal_weight": benchmark["sharpe_ratio"]},
        "same_window_alternatives": scenarios,
    }
    if preview:
        facts["preview"] = preview
    return facts


def submit_assistant_question():
    state = st.session_state
    payload = state["desk_assistant"].submit
    if not payload:
        return
    state.insight_response_id += 1
    state.insight_error = ""
    question = str(payload.get("question", "")).strip()[:1200]
    images = payload.get("images", [])
    if images and not question:
        question = "What do these images show?"
    if not question or payload.get("contextKey") != state.insight_context:
        state.insight_error = "Your study changed. Please review the selection and ask again."
        return
    try:
        if not isinstance(images, list) or len(images) > 6:
            raise ValueError("Attach up to six images per question.")
        presets = state.get("tool_presets", {})
        preview = selected_comparison(payload.get("studyTools"), presets)
        if images and not payload.get("regions"):
            facts, scope = {}, "Attached images"
        else:
            facts, scope = selection_facts(payload, state, preview)
        if facts is None:
            if "result" not in state:
                raise ValueError("Load the historical study first, or select a section in another tab.")
            facts = overview_facts(state, insight_facts, preview, presets)
            if state.get("profile_portrait", {}).get("status") == "ready":
                facts["learning_portrait"] = region_data("learning_portrait", state, None)
        if facts.get("selected_sections"):
            facts["active_profile"] = state.get("applied_profile", EXAMPLE)["label"]
            facts["assets"] = {ticker: DISPLAY_NAMES[ticker] for ticker in active_tickers()}
        if images:
            facts["image_selections"] = image_selection_facts(
                payload.get("imageSelections", []), len(images), state, presets)
        previous = [(turn["question"], turn["answer"]) for turn in state.insight_history]
        answer = ask_in_session(facts, question, previous, images=images)
    except (RuntimeError, ValueError) as error:
        state.insight_error = str(error)
    else:
        turn = {"question": question, "answer": answer, "scope": scope}
        state.insight_history = (state.insight_history + [turn])[-6:]


def study_context():
    state = st.session_state
    return f"{state.get('applied_profile', EXAMPLE)['band']}/{state.get('profile_revision', 0)}"


def on_workbench_action():
    state = st.session_state
    event = state["desk_assistant"].workbench
    if not event:
        return
    facts = {}
    if event.get("action") == "send":
        try:
            facts = workbench_facts(state, event, insight_facts)
        except ValueError as error:
            state.workbench_error = str(error)
            state.workbench_response = event.get("requestId", "")
            return
    handle_chat_event(state, event, facts)


def assistant_view():
    state = st.session_state
    context = f"{study_context()}/{state.get('study_revision', 0)}"
    if state.get("asset_experiment"):
        context += f"/{state.asset_experiment['requestId']}/{int(state.get('comparison_benchmarks', False))}"
    if state.get("insight_context") != context:
        state.update(insight_context=context, insight_history=[], insight_error="", insight_response_id=0)
    question = "Explain my ETF allocation and compare my historical return and drawdown with equal weight."
    domains = {}
    if "result" in state:
        for key, index in (("performance", state.result[2]["equity_curve"].index),
                           ("market_chart", state.historical.index)):
            domains[key] = [str(index[0].date()), str(index[-1].date())]
    catalog = dashboard_catalog(state)
    chat = workbench_view(state)
    state.workbench_has_history = bool(chat["history"])
    render_assistant({
        "workbench": chat, "regionCatalog": catalog,
        "availablePresets": {"overview": "result" in state, "market": "historical" in state,
                             "current": "current_result" in state},
        "history": state.insight_history, "error": state.insight_error, "responseId": state.insight_response_id,
        "regions": REGIONS, "defaultQuestion": question, "contextKey": context, "chartDomains": domains,
        "currentPlanKey": current_snapshot_key(state),
        "providerSettings": provider_view(state),
    }, submit_assistant_question, configure_provider, on_workbench_action)


def open_editor():
    applied = st.session_state.get("applied_answers", {})
    for question in QUESTIONNAIRE:
        key = question["id"]
        st.session_state[key] = applied.get(key)
    st.session_state.profile_open = True


def close_editor():
    st.session_state.profile_open = False


def invalidate_comparison():
    for field in ("comparison_attempt", "asset_suggestion", "suggestion_error"):
        st.session_state.pop(field, None)


def active_tickers():
    run = st.session_state.get("asset_experiment")
    return (*TICKERS, run["ticker"]) if run else TICKERS


def apply_profile(profile, answers, requested_portrait=False):
    if "historical" in st.session_state:
        cached = st.session_state.get("tool_presets", {}).get(profile["band"]) if not answers else None
        st.session_state.result = cached if cached is not None else calculate(
            profile, st.session_state.historical, st.session_state.get("study_settings", BACKTEST_SETTINGS))
    st.session_state.update(applied_profile=profile, applied_answers=answers, profile_open=False)
    st.session_state.profile_revision = st.session_state.get("profile_revision", 0) + 1
    if st.session_state.pop("current_result", None) is not None and st.session_state.get("asset_experiment"):
        st.session_state.refresh_current_universe = True
    st.session_state.pop("model_scenario", None)
    st.session_state.pop("study_action_result", None)
    invalidate_comparison()
    apply_portrait(profile, answers, requested_portrait)


def choose_preset(profile):
    try:
        apply_profile(profile, {})
    except (ValueError, RuntimeError, TypeError) as error:
        st.session_state.preset_error = f"Could not apply this profile. {error}"
    else:
        st.session_state.pop("preset_error", None)


def risk_presets():
    st.html('<p class="preset-label">Risk presets</p>')
    applied = st.session_state.get("applied_profile", EXAMPLE)
    manual_band = applied["band"]
    presets = [profile for profile in BANDS if profile["band"] in RISK_PRESETS]
    for column, profile in zip(st.columns(len(presets)), presets):
        band = profile["band"]
        column.button(profile["label"], key=f"preset_{band}", width="stretch",
                      type="primary" if manual_band == band else "secondary",
                      on_click=choose_preset, args=(profile,))
    if st.session_state.get("preset_error"):
        st.error(st.session_state.preset_error)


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
    requested_portrait = portrait_consent()
    actions = st.columns(2)
    if actions[0].button("Apply profile", key="apply_profile", type="primary", width="stretch"):
        if missing:
            st.warning("Please answer: " + " · ".join(missing))
        else:
            try:
                apply_profile(score_risk(answers), answers, requested_portrait)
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
            result = calculate(st.session_state.get("applied_profile", EXAMPLE), prices,
                               st.session_state.get("study_settings", BACKTEST_SETTINGS))
            st.session_state.update(historical=prices, result=result)
            st.session_state.pop("tool_presets", None)
            st.session_state.pop("model_scenario", None)
            invalidate_comparison()
    except (ValueError, RuntimeError, TypeError) as error:
        st.session_state.historical_error = str(error)
    else:
        st.session_state.pop("historical_error", None)


def chart_theme(chart):
    return (chart.configure(background="transparent", font="Segoe UI")
            .configure_view(stroke=None)
            .configure_axis(labelColor="#56665C", titleColor="#42554A", gridColor="#DBE1D7",
                            gridDash=[2, 4], domain=False, tickSize=0, labelPadding=6)
            .configure_legend(labelColor="#394C40", labelFontSize=12, symbolStrokeWidth=3))


def portfolio_chart(backtest):
    curves = pd.DataFrame({PORTFOLIO: backtest["equity_curve"],
                           BENCHMARK: backtest["benchmark_equity_curve"]})
    points = curves.rename_axis("Date").reset_index().melt(
        id_vars="Date", var_name="Strategy", value_name="Value")
    strategies = [PORTFOLIO, BENCHMARK]
    chart = alt.Chart(points).mark_line(strokeWidth=2.7, clip=True).encode(
        x=alt.X("Date:T", title=None, scale=alt.Scale(nice=False),
                axis=alt.Axis(format="%b %y", tickCount=alt.ExprRef(
                    expr="width < 420 ? {interval: 'month', step: 6} : {interval: 'month', step: 3}"), grid=False,
                              labelOverlap="greedy", labelSeparation=14)),
        y=alt.Y("Value:Q", title=None, scale=alt.Scale(zero=False),
                axis=alt.Axis(format="$,.0f", tickCount=5)),
        color=alt.Color("Strategy:N", scale=alt.Scale(domain=strategies, range=["#1F604C", "#88663D"]),
                        legend=alt.Legend(title=None, orient="bottom", direction="horizontal")),
        strokeDash=alt.StrokeDash("Strategy:N", scale=alt.Scale(domain=strategies, range=[[1, 0], [7, 4]]),
                                  legend=None),
        tooltip=[alt.Tooltip("Date:T", format="%d %b %Y"), "Strategy:N",
                 alt.Tooltip("Value:Q", title=f"Value ({CURRENCY})", format="$,.2f")],
    ).properties(height=235)
    st.altair_chart(chart_theme(chart), theme=None, width="stretch")


def show_holdings(allocation, amounts, amount_label):
    weights = allocation["weights"]
    shares = weights.rename_axis("ETF").reset_index(name="Weight")
    shares["Asset"] = shares["ETF"].map(DISPLAY_NAMES)
    shares["Display order"] = range(len(shares))
    shares["Amount"] = shares["ETF"].map(amounts)
    tooltip = ["ETF:N", "Asset:N", alt.Tooltip("Weight:Q", format=".1%"),
               alt.Tooltip("Amount:Q", title=amount_label, format="$,.2f")]
    arc = alt.Chart(shares[shares["Weight"] > 0]).mark_arc(
        innerRadius=54, outerRadius=74, padAngle=0.018,
        stroke="#FCFCF7", strokeWidth=1.3,
        description="ETF allocation by portfolio weight",
    ).encode(
        theta=alt.Theta("Weight:Q", stack=True),
        color=alt.Color("ETF:N", scale=alt.Scale(domain=weights.index.tolist(),
                        range=[ASSET_COLORS[ticker] for ticker in weights.index]), legend=None),
        order=alt.Order("Display order:Q"),
        tooltip=tooltip,
    )
    center = alt.Chart(pd.DataFrame({"anchor": [0]}))
    total = center.mark_text(font="Georgia", fontSize=27, color="#19372E", dy=-5).encode(
        text=alt.value(f"{weights.sum():.0%}"))
    label = center.mark_text(font="Segoe UI", fontSize=9, fontWeight="bold", color="#52645A", dy=15).encode(
        text=alt.value("ALLOCATED"))
    chart = (arc + total + label).properties(height=156).configure(
        background="transparent").configure_view(stroke=None)
    with st.container(horizontal_alignment="center"):
        st.altair_chart(chart, theme=None, width=168)
    items = []
    for ticker, weight in weights.items():
        color = ASSET_COLORS[ticker]
        cash = f'<small class="holding-cash">${amounts[ticker]:,.2f}</small>'
        items.append(f'<div class="holding-line"><i aria-hidden="true" style="background:{color}"></i>'
                     f'<span class="holding-name"><b>{escape(ticker)}</b>'
                     f'<small>{escape(DISPLAY_NAMES[ticker])}</small></span>'
                     f'<span class="holding-values"><strong class="holding-weight">{weight:.1%}</strong>{cash}</span></div>')
    st.html('<div class="holdings">' + "".join(items) + '</div>')


def study_view(profile, allocation, backtest):
    personal = bool(st.session_state.get("applied_answers"))
    source = portfolio_source()
    with st.container(key="study_header"):
        heading, presets = st.columns([1.2, 1], vertical_alignment="center", gap="large")
        heading.html(f'<header class="study-title" data-risk-band="{escape(profile["band"])}"><h1>Portfolio overview</h1>'
                     f'<p><span class="profile-name">{source} portfolio</span>'
                     f'<span class="profile-divider">/</span>{escape(profile["label"])}'
                     + (f' · Score {profile["score"]}/{profile["max_score"]}' if personal else '')
                     + '</p></header>')
        with presets.container(key="preset_strip"):
            risk_presets()
    experiment = render_universe_control(market_prices, provider_view(st.session_state)["active"]["configured"])
    if experiment:
        with st.container(key="metrics"):
            render_comparison_metrics(experiment)
        render_portrait()
        left, right = st.columns([1.7, 1], gap="medium")
        with left.container(key="performance"):
            render_comparison_performance(experiment, st.session_state.asset_experiment_curves, chart_theme)
        with right.container(key="holdings"):
            render_comparison_holdings(experiment)
        return
    metrics = backtest["metrics"]
    with st.container(key="metrics"):
        cols = st.columns(3)
        cols[0].metric("Historical total return", f"{metrics['total_return']:.2%}")
        cols[1].metric("Equal-weight return", f"{backtest['benchmark_metrics']['total_return']:.2%}")
        cols[2].metric("Maximum drawdown", f"{metrics['max_drawdown']:.2%}")
    render_portrait()
    capital = f"{backtest['assumptions']['initial_value']:,.2f}".removesuffix(".00")
    left, right = st.columns([1.7, 1], gap="medium")
    with left.container(key="performance"):
        st.subheader("Portfolio performance")
        st.caption(f"{date_range(backtest['equity_curve'])} · "
                   f"{CURRENCY} {capital} starting capital")
        portfolio_chart(backtest)
        st.caption(explain_backtest(backtest))
    with right.container(key="holdings"):
        st.subheader("Asset allocation")
        st.html(f'<div class="allocation-capital"><span>{CURRENCY} {capital} starting capital</span>'
                '<button type="button" data-open-study-tool="assumptions">Edit capital</button></div>')
        opening = allocation["weights"] * backtest["equity_curve"].iloc[0]
        show_holdings(allocation, opening, "Opening holding")
        st.caption("Opening holdings after trading fees.")


def form_number(value, label, minimum, maximum=None):
    if (isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value)
            or value < minimum or (maximum is not None and value > maximum)):
        raise ValueError(f"Enter a valid {label}.")
    return value


def run_study_tool():
    state = st.session_state
    request = state["study_workspace"].run
    if not request:
        return
    action = request.get("action")
    request_id = request.get("requestId")
    if request_id and request_id == state.get("study_action_result", {}).get("requestId"):
        return
    reply = {"action": action, "requestId": request_id}
    try:
        revision = state.get("study_revision", 0)
        if request.get("contextKey") != study_context() or request.get("studyRevision") != revision:
            raise ValueError("The study has changed. Review the settings and run again.")
        profile, allocation, _ = state.result
        if action == "backtest":
            current = state.get("study_settings", BACKTEST_SETTINGS)
            settings = {**current,
                        "initial_value": form_number(request.get("capital"), "starting capital", 0.01, 1e12),
                        "transaction_cost_bps": form_number(request.get("feeBps"), "trading fee", 0, 9999.99),
                        "rebalance": request.get("rebalance")}
            if settings["rebalance"] not in ("buy_and_hold", "daily"):
                raise ValueError("Choose a rebalancing schedule.")
            if settings != current:
                prices = state.historical.loc[TEST_START:TEST_END]
                presets = {
                    band: (preset, estimate, run_backtest(prices, estimate["weights"], settings))
                    for band, (preset, estimate, _) in state.tool_presets.items()
                }
                active = presets.get(profile["band"])
                if active is not None and active[1]["weights"].equals(allocation["weights"]):
                    backtest = active[2]
                else:
                    backtest = run_backtest(prices, allocation["weights"], settings)
                state.update(result=(profile, allocation, backtest), study_settings=settings,
                             tool_presets=presets, study_revision=revision + 1)
                invalidate_comparison()
            reply["message"] = "Backtest applied to the dashboard."
        elif action == "model":
            scenario = {**profile, "risk_aversion": form_number(request.get("riskAversion"), "risk aversion", 0.01),
                        "max_weight": form_number(request.get("maxWeightPct"), "ETF weight cap",
                                                  100 / len(allocation["weights"]), 100) / 100}
            estimate = optimize_portfolio(state.historical.loc[:ESTIMATION_END], scenario)
            state.model_scenario = {**model_summary(scenario, estimate), "requestId": request_id}
            reply["message"] = "Scenario calculated."
        else:
            raise ValueError("Choose a study tool.")
    except (RuntimeError, ValueError) as error:
        reply["error"] = str(error)
    state.study_action_result = reply


def study_dock():
    state = st.session_state
    if "result" not in state:
        return
    if "tool_presets" not in state:
        state.tool_presets = study_presets(state.historical, state.get("study_settings", BACKTEST_SETTINGS))
    content = workspace_data(state.result, state.tool_presets, study_context())
    content.update(studyRevision=state.get("study_revision", 0), actionResult=state.get("study_action_result"),
                   modelScenario=state.get("model_scenario"))
    render_workspace(content, run_study_tool)


def market_view(prices):
    st.html('<header class="study-title"><h1>Market data</h1></header>')
    tickers = prices.columns.tolist()
    if len(tickers) > len(TICKERS):
        st.caption(f"Comparison universe · Original four ETFs + {tickers[-1]}")
    with st.container(key="market_chart"):
        st.subheader("Adjusted closing prices")
        retrieved = f"Retrieved {prices.attrs['retrieved_at']}"
        if "candidate_retrieved_at" in prices.attrs:
            retrieved = (f"Original four retrieved {prices.attrs['retrieved_at']} · "
                         f"{tickers[-1]} retrieved {prices.attrs['candidate_retrieved_at']}")
        st.caption(f"{date_range(prices)} · {len(prices):,} trading dates · {prices.attrs['provider']} · {retrieved}")
        wide = prices.rename_axis("Date").reset_index()
        chart = alt.Chart(wide).transform_fold(tickers, as_=["ETF", "Close"]).mark_line(
            strokeWidth=1.8, clip=True).encode(
            x=alt.X("Date:T", title=None, scale=alt.Scale(nice=False),
                    axis=alt.Axis(grid=False, tickCount=alt.ExprRef(expr="width < 420 ? 3 : 6"),
                                  labelOverlap="greedy", labelSeparation=14)),
            y=alt.Y("Close:Q", title=f"Adjusted close ({CURRENCY})", scale=alt.Scale(zero=False)),
            color=alt.Color("ETF:N", scale=alt.Scale(domain=tickers, range=[ASSET_COLORS[t] for t in tickers]),
                            legend=alt.Legend(orient="bottom", title=None)),
            tooltip=[alt.Tooltip("Date:T", format="%d %b %Y"), "ETF:N",
                     alt.Tooltip("Close:Q", title=f"Adjusted close ({CURRENCY})", format="$,.2f")],
        ).properties(height=320)
        st.altair_chart(chart_theme(chart), theme=None, width="stretch")
    with st.container(key="market_focus_panel"):
        ticker = st.selectbox("ETF snapshot", tickers, key="market_focus", width=190)
        facts = market_brief_facts(prices, ticker)
        st.html(f'<p class="etf-reading">{facts["window"][0]} to {facts["window"][1]}'
                f' · Adjusted-close change {facts["close_change_pct"]:+.2f}%'
                f' · Annualised volatility {facts["annualized_volatility_pct"]:.2f}%</p>')
    with st.container(key="market_stats"), st.expander("Estimation-period exploratory analysis"):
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
    refresh = st.session_state.pop("refresh_recent_universe", False)
    if st.button("Check recent closes", key="recent_prices") or refresh:
        today = pd.Timestamp.now(tz="America/New_York").date()
        try:
            st.session_state.recent = market_prices(
                active_tickers(), (today - timedelta(days=21)).isoformat(), today.isoformat())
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


def remember_current_budget():
    value = st.session_state.current_capital
    if value is not None:
        st.session_state.current_budget = round(value, 2)


def current_view(profile):
    state = st.session_state
    budget = round(float(state.get("current_budget", state.get("study_settings", BACKTEST_SETTINGS)["initial_value"])), 2)
    if state.get("current_capital") != budget:
        state.current_capital = budget
    source = portfolio_source()
    st.html('<header class="study-title"><h1>Current allocation</h1>'
            f'<p><span class="profile-name">{source} portfolio</span><span class="profile-divider">/</span>'
            f'{escape(profile["label"])}</p></header>')
    with st.container(key="current_overview"):
        if state.get("asset_experiment"):
            st.caption(f"Comparison universe · Original four ETFs + {state.asset_experiment['ticker']}")
        with st.container(horizontal=True, vertical_alignment="bottom", key="current_controls"):
            st.number_input("Investment capital (USD)", min_value=0.01, max_value=1e12, step=0.01,
                            format="%.2f", key="current_capital", on_change=remember_current_budget, width=225)
            refresh = st.button("Calculate current weights", key="current_allocation")
        st.caption("Weights use three years of adjusted closing prices. Edit this budget to update the ETF amounts before fees.")
    refresh_universe = state.pop("refresh_current_universe", False)
    if refresh or refresh_universe:
        end = pd.Timestamp.now(tz="America/New_York").normalize()
        start = end - pd.DateOffset(years=3)
        try:
            with st.spinner("Updating prices and estimating weights…"):
                prices = market_prices(active_tickers(), start.date().isoformat(), end.date().isoformat())
                current = optimize_portfolio(prices, profile)
                current["metadata"].update(provider=prices.attrs["provider"],
                                           retrieved_at=prices.attrs["retrieved_at"])
            state.current_result = current
        except (ValueError, RuntimeError) as error:
            state.pop("current_result", None)
            st.error(f"Could not estimate the current allocation. {error}")
    if "current_result" in state:
        current = state.current_result
        meta = current["metadata"]
        plan = current_plan(current, budget)
        with st.container(key="current_holdings"):
            st.subheader("Planned holdings")
            st.write(f"USD {budget:,.2f} before fees · Latest close used {plan['as_of']}")
            with st.container(key="current_breakdown"):
                show_holdings(current, plan["target_amounts"], "Target amount before fees")
            mix = plan["asset_mix_pct"]
            gold = f" · Gold {mix['gold']:.1f}%" if "gold" in mix else ""
            st.caption(f"Equities {mix['stocks']:.1f}% · Treasuries {mix['bonds']:.1f}%{gold} · "
                       f"Estimated annual volatility {plan['model']['volatility_annual_pct']:.2f}%")
            st.caption(f"Estimation window {meta['estimation_start']} to {meta['estimation_end']} · "
                       f"{meta['n_observations']:,} daily returns · {meta['provider']}")


st.set_page_config(page_title="COM3115 · Portfolio desk", layout="wide")
stylesheet = Path(__file__).with_name("dashboard.css").read_text(encoding="utf-8")
st.html(f"<style>{stylesheet}</style>")
with st.container(key="masthead"):
    brand, action = st.columns([3, 2], vertical_alignment="center")
    brand.html('<div class="wordmark"><span class="brand-icon" aria-hidden="true"><i></i><i></i><i></i></span>'
               '<strong>COM3115</strong><span class="brand-rule"></span><span>Robo-Advisor</span></div>')
action.button("Edit my profile" if st.session_state.get("applied_answers") else "Create my portfolio",
              key="open_profile", on_click=open_editor)
overview, market, current_tab = st.tabs(["Overview", "Market data", "Current allocation"])
with overview:
    if "result" not in st.session_state and "historical_error" not in st.session_state:
        load_dashboard()
    if "historical_error" in st.session_state:
        if st.button("Retry market data", key="retry_market"):
            load_dashboard()
        if "historical_error" in st.session_state:
            st.error(f"The historical study is unavailable. {st.session_state.historical_error}")
    if "result" in st.session_state:
        study_view(*st.session_state.result)
    else:
        with st.container(key="preset_strip"):
            risk_presets()
        render_portrait()
with market:
    if "historical" in st.session_state:
        market_view(st.session_state.get("asset_experiment_prices", st.session_state.historical))
    else:
        st.info("Historical data and exploratory analysis are unavailable. Retry from Overview.")
    with st.container(key="recent_prices_panel"):
        recent_view()
with current_tab:
    current_view(st.session_state.get("applied_profile", EXAMPLE))
study_dock()
assistant_view()
mount_dashboard_motion()
if st.session_state.get("profile_open", False):
    edit_profile()
