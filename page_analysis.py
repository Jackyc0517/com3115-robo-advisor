"""Source dashboard facts for module attachments and the three workbench shortcuts."""
from copy import deepcopy

from selection_context import (REGIONS, TAB_REGIONS, displayed_curves, displayed_prices, experiment_snapshot,
                               image_selection_facts, region_data, selection_facts)
from study_workspace import selected_comparison


def _chart_points(frame):
    """Provide actual, evenly spaced closes for inline charts without sending every trading day."""
    last = len(frame) - 1
    count = min(last + 1, 30)
    rows = frame.iloc[[round(index * last / max(1, count - 1)) for index in range(count)]]
    return {"dates": rows.index.strftime("%Y-%m-%d").tolist(), "series": rows.round(2).to_dict("list"),
            "sampling": "Up to 30 equally spaced trading observations, including both endpoints."}


def overview_facts(state, historical_facts, comparison=None, presets=None):
    """Describe the universe actually being shown in Overview."""
    run = state.get("asset_experiment")
    if not run:
        return historical_facts(state["result"], comparison, presets or {})
    curves = displayed_curves(state)
    return {"universe_comparison": experiment_snapshot(state, run["requestId"]),
            "displayed_curves": list(curves.columns),
            "ending_values_usd": curves.iloc[-1].round(2).to_dict(),
            "analysis_focus": ("Compare the four-ETF and five-ETF historical studies using each universe's "
                               "own equal-weight benchmark. Distinguish the plotted series from unchecked "
                               "benchmarks; report changes in return and drawdown in percentage points.")}


def dashboard_catalog(state):
    """Keep recently displayed versions so cross-tab drops always use the figures the user chose."""
    catalog = []
    snapshots = state.setdefault("module_snapshots", {})
    for tab, regions in TAB_REGIONS.items():
        for key in regions:
            if key == "asset_experiment" and not state.get("asset_experiment"):
                continue
            if key == "learning_portrait" and not state.get("profile_portrait"):
                continue
            if key == "current_holdings" and "current_result" not in state:
                continue
            if "result" not in state and key not in ("current_overview", "current_holdings", "recent_prices_panel", "learning_portrait"):
                continue
            facts = region_data(key, state, None)
            if tab == "Overview" and "result" in state:
                profile, _, backtest = state["result"]
                facts = {**facts, "profile": profile["label"],
                         "test_window": [str(backtest["equity_curve"].index[i].date()) for i in (0, -1)]}
                if key == "performance":
                    facts["sampled_values_usd"] = _chart_points(displayed_curves(state))
            if key == "market_chart":
                facts["sampled_adjusted_closes"] = _chart_points(displayed_prices(state))
            entry = {"tab": tab, "region": key, "label": REGIONS[key], "facts": facts}
            versions = snapshots.setdefault(key, [])
            if not versions or versions[-1]["facts"] != facts or "version" not in versions[-1]:
                entry["facts"] = deepcopy(facts)
                entry["version"] = versions[-1].get("version", 0) + 1 if versions else 1
                versions.append(entry)
                del versions[:-24]
            latest = versions[-1]
            # Keep saved attachment identifiers stable when a page container is renamed.
            catalog.append({**latest, "domKey": "universe_comparison"} if key == "asset_experiment" else latest)
    state["workbench_catalog"] = catalog
    return catalog


def workbench_facts(state, event, historical_facts):
    if event.get("preset") == "asset_experiment":
        if not state.get("workbench_conversation") or event.get("conversationId") != state["workbench_conversation"]:
            raise ValueError("The active conversation changed. Open the comparison and explain it again.")
        result = experiment_snapshot(state, event.get("experimentRequestId"))
        return {
            "analysis_focus": ("Use this attached experiment for this question. Compare the four-ETF baseline "
                               "and five-ETF experiment against their respective equal-weight benchmarks. "
                               "Deltas are expanded minus baseline; drawdown is a positive loss magnitude, "
                               "and Sharpe differences are in ratio units. A single held-out period cannot "
                               "establish future performance. The original four ETFs remain the historical "
                               "reference. While this comparison is active, Calculate current weights uses "
                               "the expanded five ETFs and the most recent three-year estimation window. "
                               "Those current weights are a separate calculation from either historical allocation."),
            "attached_modules": [{"tab": "Overview", "region": "asset_experiment",
                                  "label": f"ETF experiment · {result['ticker']}", "facts": result}],
        }
    catalog = state.get("workbench_catalog", [])
    by_region = {item["region"]: item for item in catalog}
    requested = event.get("modules") or []
    if not isinstance(requested, list) or len(requested) > 20:
        raise ValueError("Choose up to twenty dashboard modules.")
    attachments = []
    for item in requested:
        if not isinstance(item, dict) or not isinstance(item.get("region"), str):
            raise ValueError("Choose a dashboard module first.")
        versions = state.get("module_snapshots", {}).get(item["region"], [])
        source = next((entry for entry in reversed(versions) if entry["tab"] == item.get("tab") and
                       entry["facts"] == item.get("facts")), None)
        if source is None:
            raise ValueError("This module snapshot expired. Remove it and add the module again.")
        attachments.append(source)
    preset = event.get("preset")
    if (preset in ("overview", "market", "current") and event.get("contextKey") is not None
            and state.get("insight_context") is not None and event["contextKey"] != state["insight_context"]):
        raise ValueError("The displayed study changed. Select the page analysis again.")
    presets = state.get("tool_presets", {})
    comparison = selected_comparison(event.get("studyTools"), presets)
    facts = {}
    if preset == "overview" and "result" in state:
        facts = overview_facts(state, historical_facts)
        if not state.get("asset_experiment"):
            backtest = state["result"][2]
            facts["ending_values_usd"] = {"portfolio": round(float(backtest["equity_curve"].iloc[-1]), 2),
                                          "equal_weight": round(float(backtest["benchmark_equity_curve"].iloc[-1]), 2)}
            facts["analysis_focus"] = "Compare historical returns, drawdowns, and ending values with equal weight."
        attachments.extend(by_region[key] for key in ("metrics", "performance", "holdings") if by_region[key] not in attachments)
    elif preset in ("market", "current"):
        key = "market_focus_panel" if preset == "market" else "current_holdings"
        if key not in by_region:
            raise ValueError("Load this page's data before requesting its analysis.")
        facts = {**by_region[key]["facts"], "analysis_focus": (
            "Explain observed ETF price change, volatility and drawdown during this window." if preset == "market" else
            "Explain the budget, ETF amounts, concentration and estimated risk before fees.")}
        if by_region[key] not in attachments:
            attachments.append(by_region[key])
    elif preset:
        raise ValueError("Load this page's data before requesting its analysis.")
    elif event.get("regions"):
        facts, _ = selection_facts(event, state, comparison)
        facts = facts or {}
    elif not attachments and not event.get("images") and not event.get("chart"):
        tab = event.get("tab", "Overview")
        if not state.get("workbench_has_history") and tab == "Overview" and "result" in state:
            facts = overview_facts(state, historical_facts, comparison, presets)
        elif not state.get("workbench_has_history") and tab in TAB_REGIONS:
            facts["visible_modules"] = [entry for entry in catalog if entry["tab"] == tab]
        else:
            facts["visible_tab"] = tab
    if event.get("images"):
        facts["image_selections"] = image_selection_facts(event.get("imageSelections"), len(event["images"]), state, presets)
    if attachments:
        facts["attached_modules"] = attachments
    if comparison and not preset:
        facts["visible_comparison"] = ({**comparison, "scope": "Risk profile comparison for the original four ETFs"}
                                      if state.get("asset_experiment") else comparison)
    return facts
