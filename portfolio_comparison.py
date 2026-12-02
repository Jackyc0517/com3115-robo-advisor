"""Compare two model portfolios on the dashboard's historical study."""
from config import CURRENCY


_METRICS = {
    "total_return": "Total return",
    "max_drawdown": "Maximum drawdown",
    "annualized_volatility": "Annualised volatility",
}


def _percent(value):
    return round(float(value) * 100, 6)


def profile_facts(result):
    """Summarise historical metrics and initial holdings in percentage units."""
    profile, allocation, backtest = result
    return {
        "band": profile["band"], "label": profile["label"],
        **{key + "_pct": _percent(backtest["metrics"][key]) for key in _METRICS},
        "initial_weights_pct": {
            ticker: _percent(weight) for ticker, weight in allocation["weights"].items()
        },
    }


def comparison_facts(first_result, second_result):
    """Compare results from the same historical prices; subtract before rounding to points."""
    _, first_allocation, first_test = first_result
    _, second_allocation, second_test = second_result
    first_meta = first_allocation["metadata"]
    dates = first_test["equity_curve"].index
    settings = first_test["assumptions"]
    if not dates.equals(second_test["equity_curve"].index) or settings != second_test["assumptions"]:
        raise ValueError("Both profiles must use the same trading dates and costs.")
    differences = {
        key: _percent(second_test["metrics"][key] - first_test["metrics"][key]) for key in _METRICS
    }
    differences["initial_weights"] = {
        ticker: _percent(second_allocation["weights"][ticker] - weight)
        for ticker, weight in first_allocation["weights"].items()
    }
    return {
        "period": {"estimation_start": first_meta["estimation_start"],
                   "estimation_end": first_meta["estimation_end"],
                   "backtest_start": dates[0].date().isoformat(),
                   "backtest_end": dates[-1].date().isoformat()},
        "assumptions": {"currency": CURRENCY, "initial_value": float(settings["initial_value"]),
                        "transaction_cost_bps": float(settings["transaction_cost_bps"]),
                        "rebalance": settings["rebalance"]},
        "first": profile_facts(first_result), "second": profile_facts(second_result),
        "second_minus_first_pp": differences,
    }
