"""Small, calculated data payload for the browser's three analysis tools."""
from config import CURRENCY
from dashboard_components import local_component
from portfolio_comparison import comparison_facts, profile_facts
from risk import BANDS


def render_workspace(data, on_run=None):
    component = local_component("portfolio_study_tools", "study_component", "tools")
    return component(data=data, key="study_workspace", on_run_change=on_run, isolate_styles=False, height=0)


def model_summary(profile, allocation):
    """Return optimizer outputs in percentage units for the applied or trial model."""
    return {
        "riskAversion": float(profile["risk_aversion"]), "maxWeightPct": float(profile["max_weight"]) * 100,
        "expectedReturnPct": float(allocation["expected_return_annual"]) * 100,
        "volatilityPct": float(allocation["volatility_annual"]) * 100,
        "weightsPct": {ticker: float(weight) * 100 for ticker, weight in allocation["weights"].items()},
    }


def workspace_data(result, presets, context_key):
    profile, allocation, backtest = result
    metrics = []
    for label, field, fmt in [
        ("Total return", "total_return", ".2%"), ("Annualised growth", "cagr", ".2%"),
        ("Annualised volatility", "annualized_volatility", ".2%"),
        ("Sharpe ratio", "sharpe_ratio", ".2f"), ("Maximum drawdown", "max_drawdown", ".2%"),
    ]:
        metrics.append({"label": label, "portfolio": format(backtest["metrics"][field], fmt),
                        "benchmark": format(backtest["benchmark_metrics"][field], fmt)})

    profiles = []
    for band in BANDS:
        if band["band"] in presets:
            profiles.append(profile_facts(presets[band["band"]]))
        else:
            profiles.append({"band": band["band"], "label": band["label"],
                             "error": "Historical comparison unavailable for this profile."})

    meta = allocation["metadata"]
    dates = backtest["equity_curve"].index
    settings = backtest["assumptions"]
    capital = float(settings["initial_value"])
    capital_label = f"{capital:,.2f}".removesuffix(".00")
    portfolio_end = float(backtest["equity_curve"].iloc[-1])
    benchmark_end = float(backtest["benchmark_equity_curve"].iloc[-1])
    mode = "buy and hold" if settings["rebalance"] == "buy_and_hold" else "rebalance daily"
    return {
        "contextKey": context_key, "activeBand": profile["band"], "profiles": profiles, "metrics": metrics,
        "backtestSettings": {"capital": capital, "feeBps": float(settings["transaction_cost_bps"]),
                             "rebalance": settings["rebalance"], "currency": CURRENCY},
        "capitalRows": [
            ["Starting capital", f"{capital:,.2f}", f"{capital:,.2f}"],
            ["Ending value", f"{portfolio_end:,.2f}", f"{benchmark_end:,.2f}"],
            ["Net gain / loss", f"{portfolio_end - capital:+,.2f}", f"{benchmark_end - capital:+,.2f}"],
        ],
        "modelBaseline": model_summary(profile, allocation),
        "assumptions": (f"Both strategies {mode}, paying {settings['transaction_cost_bps']:g} bps per "
                        "traded dollar. The backtest uses the held-out period after the reserved validation year."),
        "modelNotes": [
            f"The applied portfolio has an estimated annual return of {allocation['expected_return_annual']:.2%} "
            f"and annual volatility of {allocation['volatility_annual']:.2%}.",
            f"The applied Markowitz model balances expected return and variance with a risk-aversion coefficient "
            f"of {profile['risk_aversion']:g} and a {profile['max_weight']:.0%} cap per ETF.",
            f"Estimated on {meta['n_observations']:,} returns from {meta['estimation_start']} "
            f"to {meta['estimation_end']}. {meta['expected_return_basis'].capitalize()}.",
        ],
        "comparisonCaption": (f"Backtest {dates[0]:%Y-%m-%d} to {dates[-1]:%Y-%m-%d} · "
                              f"{CURRENCY} {capital_label} starting capital · "
                              f"{settings['transaction_cost_bps']:g} bps per traded dollar · {mode}"),
    }


def selected_comparison(selection, presets):
    """Read the visible band IDs; source all figures from the server's own results."""
    if not isinstance(selection, dict) or selection.get("activeTool") != "comparison":
        return None
    first, second = selection.get("firstBand"), selection.get("secondBand")
    if isinstance(first, str) and isinstance(second, str) and first != second and first in presets and second in presets:
        return comparison_facts(presets[first], presets[second])
    return None
