"""Check exact cash apportionment and the facts used by the current allocation view."""
from decimal import Decimal
import json

import pandas as pd
import pytest

from config import TICKERS
from current_allocation import current_plan


def result(weights):
    return {
        "weights": pd.Series(dict(zip(TICKERS, weights))),
        "expected_return_annual": 0.04123, "volatility_annual": 0.10123,
        "metadata": {"estimation_start": "2023-12-01", "estimation_end": "2026-11-30",
                     "provider": "prices-fixture", "method": "mean-variance", "risk_label": "Balanced",
                     "questionnaire_answers": ["private"], "historical_portfolio": "unrelated"},
    }


def test_plan_uses_current_window_and_model_and_discloses_units():
    plan = current_plan(result([0.4, 0.36, 0.24, 0]), 15000)
    assert plan["window"] == ["2023-12-01", "2026-11-30"]
    assert (plan["as_of"], plan["profile"], plan["provider"], plan["method"]) == (
        plan["window"][1], "Balanced", "prices-fixture", "mean-variance")
    assert plan["currency"] == "USD" and plan["before_fees"] is True
    assert plan["weights_pct"] == dict(zip(TICKERS, [40, 36, 24, 0]))
    assert plan["target_amounts"] == dict(zip(TICKERS, [6000, 5400, 3600, 0]))
    assert plan["asset_mix_pct"] == {"stocks": 76, "bonds": 24}
    assert plan["model"] == {"expected_return_annual_pct": 4.123, "volatility_annual_pct": 10.123}
    serialized = json.dumps(plan, allow_nan=False)
    assert "private" not in serialized and "unrelated" not in serialized


@pytest.mark.parametrize(("weights", "budget", "expected_cents"), [
    ([0.25, 0.25, 0.25, 0.25], "0.03", [1, 1, 1, 0]),
    ([0, 0.499998, 0.500002, 0], "0.01", [0, 0, 1, 0]),
    ([0.4, 0.36, 0.23999999999999994, 0], "999999999999.99", None),
])
def test_amounts_conserve_cents_using_unrounded_weights(weights, budget, expected_cents):
    plan = current_plan(result(weights), Decimal(budget))
    cents = [Decimal(str(plan["target_amounts"][ticker])) * 100 for ticker in TICKERS]
    assert all(amount == int(amount) for amount in cents)
    assert sum(cents) == Decimal(budget) * 100
    if expected_cents is not None:
        assert cents == expected_cents


@pytest.mark.parametrize("budget", [0, -1, 1.234, float("inf"), float("nan")])
def test_rejects_invalid_budget(budget):
    with pytest.raises(ValueError, match="budget"):
        current_plan(result([0.25] * 4), budget)
