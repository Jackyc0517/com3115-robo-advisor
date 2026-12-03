"""Resolve visible dashboard selections against the portfolio study's calculated data."""

import json

import pandas as pd

import data
from config import BACKTEST_SETTINGS, CURRENCY, ESTIMATION_END, TICKERS
from current_allocation import current_plan
from portfolio_comparison import profile_facts
from study_workspace import selected_comparison
from study_notes import market_brief_facts


REGIONS = {
    "metrics": "Historical metrics", "performance": "Portfolio performance",
    "holdings": "Initial ETF allocation", "comparison": "Risk profile comparison", "learning_portrait": "Learning portrait",
    "assumptions": "Backtest assumptions", "model_estimates": "Allocation model",
    "market_chart": "Historical ETF prices", "market_stats": "Market statistics",
    "recent_prices_panel": "Recent closes", "current_overview": "Current allocation method",
    "current_holdings": "Current ETF weights",
    "study_header": "Portfolio profile", "market_focus_panel": "ETF snapshot",
    "asset_experiment": "ETF universe experiment",
}
TAB_REGIONS = {
    "Overview": ("study_header", "metrics", "performance", "holdings", "learning_portrait", "asset_experiment"),
    "Market data": ("market_chart", "market_focus_panel", "market_stats", "recent_prices_panel"),
    "Current allocation": ("current_overview", "current_holdings"),
}
STUDY_REGIONS = ("comparison", "assumptions", "model_estimates")


def experiment_snapshot(state, request_id):
    """Resolve the visible completed run, using only the server's calculation."""
    result = state.get("asset_experiment")
    if (not isinstance(request_id, str) or not request_id.strip() or not isinstance(result, dict)
            or result.get("requestId") != request_id or result.get("error")):
        raise ValueError("This experiment is no longer current. Run the comparison again before explaining it.")
    keys = ("requestId", "ticker", "candidate", "period", "model", "execution", "baseline", "expanded", "delta")
    if not all(key in result for key in keys):
        raise ValueError("Run the ETF experiment before requesting an explanation.")
    # The workbench or its callers may retain the attachment after a new run.
    return json.loads(json.dumps({key: result[key] for key in keys}, allow_nan=False))


def current_snapshot_key(state):
    return [state.get("current_capital"), state.get("current_result", {}).get("metadata", {}).get("retrieved_at")]


def displayed_prices(state):
    if state.get("asset_experiment"):
        return state["asset_experiment_prices"]
    return state.get("historical")


def displayed_curves(state):
    run = state.get("asset_experiment")
    if run:
        labels = {"baseline": "Original", "expanded": "With " + run["ticker"]}
        if state.get("comparison_benchmarks"):
            labels.update(baseline_equal_weight="Original equal weight",
                          expanded_equal_weight=run["ticker"] + " set equal weight")
        return state["asset_experiment_curves"][list(labels)].rename(columns=labels)
    backtest = state["result"][2]
    return pd.DataFrame({"Portfolio": backtest["equity_curve"], "Equal weight": backtest["benchmark_equity_curve"]})


def chart_summary(frame, bounds=None):
    """Summarise the trading dates inside a brush on a linear calendar-time axis."""
    if isinstance(bounds, list) and len(bounds) == 2 and all(isinstance(x, (int, float)) for x in bounds):
        left, right = sorted(bounds)
        if 0 <= left <= right <= 1:
            start, end = frame.index[0], frame.index[-1]
            window_start, window_end = start + (end - start) * left, start + (end - start) * right
            frame = frame.loc[window_start:window_end]
            if frame.empty:
                return {"from": str(window_start.date()), "to": str(window_end.date()), "trading_closes": 0}
    values = {}
    for name, series in frame.items():
        values[name] = {
            "first_close": round(float(series.iloc[0]), 2), "last_close": round(float(series.iloc[-1]), 2),
            "minimum": round(float(series.min()), 2), "minimum_date": str(series.idxmin().date()),
            "maximum": round(float(series.max()), 2), "maximum_date": str(series.idxmax().date()),
            "close_to_close_change_pct": round(float(series.iloc[-1] / series.iloc[0] - 1) * 100, 3),
            "within_window_drawdown_pct": round(float((1 - series / series.cummax()).max()) * 100, 3),
        }
    return {"from": str(frame.index[0].date()), "to": str(frame.index[-1].date()),
            "trading_closes": len(frame), "currency": CURRENCY, "series": values}


def region_data(key, state, bounds, preview=None):
    run = state.get("asset_experiment")
    tickers = list(run["expanded"]["tickers"]) if run else list(TICKERS)
    if run and key in ("metrics", "performance", "holdings", "asset_experiment"):
        base, expanded = run["baseline"], run["expanded"]
        scope = {"experiment_request_id": run["requestId"], "original_tickers": list(base["tickers"]),
                 "expanded_tickers": tickers, "period": dict(run["period"])}
        if key == "asset_experiment":
            return experiment_snapshot(state, run["requestId"])
        if key == "performance":
            return {**scope, "account_values": chart_summary(displayed_curves(state), bounds)}
        if key == "holdings":
            fields = ("weights_pct", "opening_value_usd", "opening_holdings_usd")
            original = {field: base[field] for field in fields}
            for field in ("weights_pct", "opening_holdings_usd"):
                original[field] = {ticker: base[field].get(ticker, 0.0) for ticker in tickers}
            return {**scope, "starting_capital_usd": run["execution"]["initial_value"],
                    "original": original,
                    "expanded": {field: expanded[field] for field in fields},
                    "change_in_weight_pp": run["delta"]["weights_pp"]}
        return {**scope, "original_return_pct": base["metrics"]["total_return_pct"],
                "expanded_return_pct": expanded["metrics"]["total_return_pct"],
                "original_maximum_drawdown_pct": base["metrics"]["max_drawdown_pct"],
                "expanded_maximum_drawdown_pct": expanded["metrics"]["max_drawdown_pct"],
                "expanded_minus_original_pp": {key: run["delta"]["metrics"][key]
                                               for key in ("total_return_pct", "max_drawdown_pct")}}
    prices = displayed_prices(state)
    if key == "study_header" and "result" in state:
        profile = state["result"][0]
        return {"risk_profile": profile["label"], "risk_aversion": profile["risk_aversion"],
                "maximum_etf_weight_pct": profile["max_weight"] * 100, "displayed_universe": tickers}
    if key == "learning_portrait":
        portrait = state.get("profile_portrait")
        if not portrait:
            return {"status": "A questionnaire portrait has not been requested."}
        facts = dict(portrait["facts"])
        if portrait["status"] == "ready":
            facts["displayed_portrait"] = portrait["message"]
        return facts
    if key == "recent_prices_panel":
        recent = state.get("recent")
        if recent is None:
            return {"status": "Use Check recent closes to load this table.", "universe_tickers": tickers}
        rows = recent.tail(5).copy()
        rows.index = rows.index.strftime("%Y-%m-%d")
        return {"currency": CURRENCY, "adjusted_closes": rows.round(2).to_dict("index")}
    if key in ("current_overview", "current_holdings"):
        current = state.get("current_result")
        capital = state.get("current_capital", state.get("study_settings", BACKTEST_SETTINGS)["initial_value"])
        if current is None:
            return {"method": "Three years of adjusted daily closes.", "status": "Current weights have not been calculated.",
                    "capital": capital, "currency": CURRENCY, "universe_tickers": tickers}
        return current_plan(current, capital)
    if prices is None:
        return {"status": "The historical study is unavailable."}
    if key == "market_chart":
        return {"adjusted_close": chart_summary(prices, bounds), "universe_tickers": list(prices.columns),
                "provider": prices.attrs.get("provider", state["historical"].attrs.get("provider"))}
    if key == "market_focus_panel":
        ticker = state.get("market_focus")
        return market_brief_facts(prices, ticker if ticker in prices.columns else prices.columns[0])
    if key == "market_stats":
        sample = prices.loc[:ESTIMATION_END]
        snapshot = data.summarize_prices(sample)
        stats = snapshot["descriptive_stats"][["annualized_mean", "annualized_volatility"]] * 100
        return {"window": [str(sample.index[0].date()), str(sample.index[-1].date())],
                "annualized_stats_pct": json.loads(stats.T.to_json(double_precision=4)),
                "correlation": json.loads(snapshot["correlation"].to_json(double_precision=4))}
    profile, allocation, backtest = state["result"]
    if key == "comparison":
        return preview or {"status": "Choose two profiles in Compare risk profiles."}
    if key == "performance":
        return {"account_values": chart_summary(displayed_curves(state), bounds)}
    if key == "holdings":
        opening = float(backtest["equity_curve"].iloc[0])
        return {"initial_weights_pct": profile_facts(state["result"])["initial_weights_pct"],
                "currency": CURRENCY, "starting_capital": float(backtest["assumptions"]["initial_value"]),
                "initial_holdings_value": round(opening, 2),
                "opening_holdings_by_etf": (allocation["weights"] * opening).round(2).to_dict(),
                "transaction_cost_bps": float(backtest["assumptions"]["transaction_cost_bps"])}
    if key == "model_estimates":
        meta = allocation["metadata"]
        model = {"method": meta["method"], "risk_aversion": profile["risk_aversion"],
                "max_weight_pct": profile["max_weight"] * 100, "window": [meta["estimation_start"], meta["estimation_end"]],
                "applied_weights_pct": (allocation["weights"] * 100).to_dict(),
                "estimated_return_pct": allocation["expected_return_annual"] * 100,
                "estimated_volatility_pct": allocation["volatility_annual"] * 100}
        if state.get("model_scenario"):
            model["what_if_scenario"] = {k: v for k, v in state["model_scenario"].items() if k != "requestId"}
        return model
    if key == "assumptions":
        return {"execution": {k: backtest["assumptions"][k] for k in BACKTEST_SETTINGS},
                "currency": CURRENCY, "opening_holdings_value": round(float(backtest["equity_curve"].iloc[0]), 2),
                "ending_portfolio_value": round(float(backtest["equity_curve"].iloc[-1]), 2),
                "ending_equal_weight_value": round(float(backtest["benchmark_equity_curve"].iloc[-1]), 2),
                "portfolio_metrics_fraction_except_sharpe": backtest["metrics"],
                "equal_weight_metrics_fraction_except_sharpe": backtest["benchmark_metrics"]}
    return {"portfolio_metrics_fraction_except_sharpe": backtest["metrics"],
            "equal_weight_metrics_fraction_except_sharpe": backtest["benchmark_metrics"]}


def selection_facts(payload, state, preview=None):
    """Use only known sections from the active tab. Keep the client excerpt separate from the figures."""
    tab = payload.get("tab", "Overview")
    if tab not in TAB_REGIONS:
        tab = "Overview"
    tools = payload.get("studyTools")
    requested = tools.get("activeTool") if isinstance(tools, dict) else None
    active = requested if requested in STUDY_REGIONS and "result" in state else None
    available = [key for key in TAB_REGIONS[tab] if key != "asset_experiment" or state.get("asset_experiment")]
    if active:
        available.append(active)
    regions = [key for key in available if key in payload.get("regions", [])]
    if not regions and tab == "Overview":
        return None, tab
    blocks = {}
    for key in regions or available:
        block = region_data(key, state, payload.get("xRanges", {}).get(key), preview)
        excerpt = payload.get("excerpts", {}).get(key, [])
        if isinstance(excerpt, list) and excerpt and key in regions:
            block = {**block, "visible_labels": [part[:120] for part in excerpt[:8] if isinstance(part, str)]}
        blocks[key] = block
    labels = []
    for key in regions:
        label = REGIONS[key]
        if key in ("performance", "market_chart") and key in payload.get("xRanges", {}):
            window = blocks[key].get("account_values") or blocks[key].get("adjusted_close")
            if window:
                label += f" ({window['from']} to {window['to']})"
        labels.append(label)
    scope = ", ".join(labels) or (f"{tab} · {REGIONS[active]}" if active else tab)
    return {"tab": tab, "selected_sections": blocks}, scope


def image_selection_facts(selections, count, state, presets):
    """Match each attached image with the dashboard context at capture time."""
    entries = []
    for index in range(count):
        item = selections[index] if isinstance(selections, list) and index < len(selections) else None
        entry = {"image_number": index + 1}
        entries.append(entry)
        if not isinstance(item, dict):
            entry["source"] = "Attached image"
            continue
        entry.update(source="Dashboard capture", tab=item.get("tab"))
        regions = [key for key in REGIONS if key in item.get("regions", [])]
        tools = item.get("studyTools") or {}
        old_scenario = ("model_estimates" in regions and
                        tools.get("modelRequestId") != (state.get("model_scenario") or {}).get("requestId"))
        run_id = (state.get("asset_experiment") or {}).get("requestId")
        if "experimentRequestId" in item:
            old_experiment = item["experimentRequestId"] != run_id
        else:
            old_experiment = "asset_experiment" in regions and tools.get("experimentRequestId") != run_id
        old_budget = (any(key in regions for key in ("current_overview", "current_holdings")) and
                      item.get("currentPlanKey") != current_snapshot_key(state))
        captured = item.get("moduleVersions") or {}
        catalog = state.get("workbench_catalog", [])
        shown = {entry["region"]: entry.get("version") for entry in catalog}
        old_module = any(key in captured and captured[key] != shown.get(key) for key in regions)
        if item.get("contextKey") != state.get("insight_context") or old_scenario or old_experiment or old_budget or old_module:
            entry["snapshot"] = "Earlier dashboard state. Read the figures from this image."
            entry["sections"] = [REGIONS[key] for key in regions]
        elif regions:
            selected, _ = selection_facts(item, state, selected_comparison(tools, presets))
            if selected:
                entry.update(selected)
    return entries
