"""Compare historical study outputs with transparent, offline price paths."""
import json

import pandas as pd
import pytest

from backtest import run_backtest
from portfolio_comparison import comparison_facts, profile_facts
from risk import BANDS


def study_result(band, weights, fee_bps=10, start="2024-01-02"):
    # The second ETF drops 20% on the middle close and then recovers.
    prices = pd.DataFrame({"BOND": [100, 100, 100], "STOCK": [100, 80, 120]},
                          index=pd.bdate_range(start, periods=3))
    profile = next(item for item in BANDS if item["band"] == band)
    allocation = {"weights": pd.Series(weights),
                  "metadata": {"estimation_start": "2022-01-03", "estimation_end": "2022-12-30",
                               "n_observations": 260}}
    backtest = run_backtest(prices, allocation["weights"], {"transaction_cost_bps": fee_bps})
    return profile, allocation, backtest


def test_percent_units_costs_and_signed_differences_by_ticker():
    first = study_result("conservative", {"BOND": 0.8, "STOCK": 0.2})
    second = study_result("growth", {"STOCK": 0.6, "BOND": 0.4})
    facts = comparison_facts(first, second)

    # Entry fees reduce invested capital to 1 / 1.001 of the starting value.
    assert facts["first"] == profile_facts(first)
    assert facts["first"]["total_return_pct"] == pytest.approx(100 * (1.04 / 1.001 - 1))
    assert facts["second"]["max_drawdown_pct"] == pytest.approx(100 * (1 - 0.88 / 1.001))
    delta = facts["second_minus_first_pp"]
    assert delta["total_return"] == pytest.approx(8 / 1.001)
    assert delta["max_drawdown"] == pytest.approx(8 / 1.001)
    assert delta["initial_weights"] == pytest.approx({"BOND": -40, "STOCK": 40})
    assert comparison_facts(second, first)["second_minus_first_pp"]["total_return"] == -delta["total_return"]
    assert facts["period"]["backtest_start"] == "2024-01-02"
    assert facts["period"]["backtest_end"] == "2024-01-04"
    assert facts["assumptions"]["transaction_cost_bps"] == 10
    assert json.loads(json.dumps(facts, allow_nan=False)) == facts


@pytest.mark.parametrize("change,match", [
    ({"start": "2024-01-03"}, "trading dates"),
    ({"fee_bps": 20}, "costs"),
])
def test_rejects_different_historical_windows_or_costs(change, match):
    first = study_result("conservative", {"BOND": 0.8, "STOCK": 0.2})
    second = study_result("growth", {"BOND": 0.4, "STOCK": 0.6}, **change)
    with pytest.raises(ValueError, match=match):
        comparison_facts(first, second)
