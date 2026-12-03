"""Check the comparison panels as rendered by Streamlit's overview components."""
import json

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from overview_comparison import _comparison_reading


def overview_panels(snapshot, curves):
    from overview_comparison import (render_comparison_holdings, render_comparison_metrics,
                                     render_comparison_performance)
    render_comparison_metrics(snapshot)
    render_comparison_performance(snapshot, curves, lambda chart: chart.configure_view(stroke=None))
    render_comparison_holdings(snapshot)


@pytest.fixture
def snapshot():
    original = {"VTI": 40, "VXUS": 30, "IEF": 20, "SHY": 10}
    expanded = {"VTI": 36, "VXUS": 27, "IEF": 18, "SHY": 9, "TIP": 10}

    def side(weights, gain, drawdown):
        return {"tickers": list(weights), "weights_pct": weights,
                "opening_value_usd": 9900, "opening_holdings_usd": {k: 99 * w for k, w in weights.items()},
                "equal_weights_pct": dict.fromkeys(weights, 100 / len(weights)),
                "metrics": {"total_return_pct": gain, "max_drawdown_pct": drawdown}}

    return {"candidate": {"ticker": "TIP"}, "execution": {"initial_value": 10000},
            "period": {"test_start": "2024-01-02", "test_end": "2024-01-04"},
            "baseline": side(original, 1.32, 5.0), "expanded": side(expanded, 1.52, 4.25),
            "delta": {"metrics": {"total_return_pct": 0.20, "max_drawdown_pct": -0.75}}}


def test_visible_curves_headlines_and_holding_values(snapshot):
    curves = pd.DataFrame({"baseline": [9900, 10020, 10132], "expanded": [9900, 10035, 10152],
                           "baseline_equal_weight": [9900, 10030, 10138],
                           "expanded_equal_weight": [9900, 10070, 10110]},
                          index=pd.bdate_range("2024-01-02", periods=3))
    app = AppTest.from_function(overview_panels, args=(snapshot, curves), default_timeout=25).run()
    assert not app.exception
    assert [m.value for m in app.metric] == ["1.32%", "1.52%", "4.25%"]
    original_labels = ["Original", "With TIP"]

    def chart_series():
        spec = json.loads(app.get("arrow_vega_lite_chart")[0].proto.spec)
        return spec["transform"][0]["fold"], [item["field"] for item in spec["encoding"]["tooltip"]][1:]

    assert chart_series() == (original_labels, original_labels)
    html = "".join(el.proto.body for el in app.get("html"))
    assert 'data-open-study-tool="assumptions"' in html
    assert html.count('<th scope="row">') == 5
    tip_row = html.split('<th scope="row">TIP</th>')[1].split("</tr>")[0]
    for text in ("0.0%", "$0.00", "10.0%", "$990.00"):
        assert text in tip_row
    assert any("each portfolio invested $9,900.00" in c.value for c in app.caption)
    app.checkbox(key="comparison_benchmarks").check().run()
    assert not app.exception
    benchmark_labels = original_labels + ["Original equal weight", "TIP set equal weight"]
    assert chart_series() == (benchmark_labels, benchmark_labels)


def test_drawdown_direction_and_negligible_changes_read_correctly(snapshot):
    assert "loss narrowed by 0.75 percentage points" in _comparison_reading(snapshot)
    snapshot["delta"]["metrics"] = {"total_return_pct": 1e-12, "max_drawdown_pct": 0.003}
    snapshot["expanded"]["weights_pct"]["TIP"] = 0
    reading = _comparison_reading(snapshot)
    assert "total return was unchanged" in reading
    assert "loss deepened by less than 0.01 percentage points" in reading
    assert "zero to TIP" in reading and "started at 20% in it" in reading
