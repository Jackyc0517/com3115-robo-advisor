"""The assistant follows the historical charts and holdings actually displayed."""
import pytest

from asset_experiment import run_asset_experiment
from backtest import run_backtest
from config import BACKTEST_SETTINGS, ESTIMATION_END, TEST_END, TEST_START
from optimizer import optimize_portfolio
from page_analysis import dashboard_catalog, workbench_facts
from risk import BANDS
from selection_context import image_selection_facts, region_data, selection_facts
from test_asset_experiment import prices


def test_active_universe_matches_chart_legend_market_metrics_holdings_and_saved_selections(prices):
    base, candidate = prices
    profile = BANDS[2]
    alloc = optimize_portfolio(base.loc[:ESTIMATION_END], profile)
    backtest = run_backtest(base.loc[TEST_START:TEST_END], alloc["weights"], BACKTEST_SETTINGS)
    state = {"result": (profile, alloc, backtest), "historical": base, "insight_context": "first"}
    old = next(e for e in dashboard_catalog(state) if e["region"] == "performance")
    assert list(old["facts"]["account_values"]["series"]) == ["Portfolio", "Equal weight"]
    run, curves = run_asset_experiment(base, candidate, "GLD", profile, BACKTEST_SETTINGS, include_curves=True)
    all_prices = base.assign(GLD=candidate["GLD"])
    state.update(asset_experiment={**run, "requestId": "g1", "ticker": "GLD"}, market_focus="GLD",
                 asset_experiment_curves=curves, asset_experiment_prices=all_prices)
    catalog = {entry["region"]: entry for entry in dashboard_catalog(state)}
    assert catalog["asset_experiment"]["domKey"] == "universe_comparison"
    assert catalog["asset_experiment"]["tab"] == "Overview"
    assert catalog["performance"]["facts"]["sampled_values_usd"]["series"].keys() == {"Original", "With GLD"}
    assert catalog["metrics"]["facts"]["expanded_return_pct"] == run["expanded"]["metrics"]["total_return_pct"]
    assert catalog["holdings"]["facts"]["original"]["opening_holdings_usd"]["GLD"] == 0
    assert catalog["holdings"]["facts"]["expanded"]["opening_holdings_usd"] == run["expanded"]["opening_holdings_usd"]
    assert catalog["market_focus_panel"]["facts"]["ticker"] == "GLD"
    assert "GLD" in catalog["market_chart"]["facts"]["sampled_adjusted_closes"]["series"]
    assert "GLD" in catalog["market_stats"]["facts"]["correlation"]
    assert "GLD" in catalog["current_overview"]["facts"]["universe_tickers"]
    raw, _ = selection_facts({"tab": "Overview", "regions": ["performance"], "xRanges":{"performance":[.3,.7]}}, state)
    cropped = raw["selected_sections"]["performance"]["account_values"]
    assert cropped["trading_closes"] < len(curves) and set(cropped["series"]) == {"Original", "With GLD"}
    assert cropped["series"]["With GLD"]["last_close"] == round(curves.loc[cropped["to"],"expanded"], 2)

    state["comparison_benchmarks"] = True
    new = next(e for e in dashboard_catalog(state) if e["region"] == "performance")
    assert set(new["facts"]["account_values"]["series"]) == {"Original", "With GLD", "Original equal weight", "GLD set equal weight"}
    def baseline_only(*args):
        raise AssertionError("Four-asset baseline facts must not stand in for the visible comparison")
    for event in ({"preset":"overview"}, {"tab":"Overview"}):
        facts = workbench_facts(state, event, baseline_only)
        assert facts["universe_comparison"]["requestId"] == "g1"
        assert facts["ending_values_usd"]["GLD set equal weight"] == round(curves["expanded_equal_weight"].iloc[-1],2)
    assert workbench_facts(state, {"preset":"market"}, baseline_only)["ticker"] == "GLD"
    with pytest.raises(ValueError, match="displayed study changed"):
        workbench_facts(state, {"preset":"overview", "contextKey":"before-toggle"}, baseline_only)

    # An earlier four-fund attachment stays frozen after switching to five, and vice versa.
    frozen = workbench_facts(state, {"modules":[old]}, baseline_only)["attached_modules"][0]
    assert set(frozen["facts"]["account_values"]["series"]) == {"Portfolio", "Equal weight"}
    state.pop("asset_experiment")
    dashboard_catalog(state)
    assert workbench_facts(state, {"modules":[new]}, baseline_only)["attached_modules"][0] == new
    assert region_data("market_focus_panel",state,None)["ticker"] == base.columns[0]
    stale = image_selection_facts([{"contextKey":"first","tab":"Overview","regions":["performance"],
                                    "experimentRequestId":"g1"}],1,state,{})[0]
    assert "snapshot" in stale and "selected_sections" not in stale
