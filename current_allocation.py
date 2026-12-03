"""Translate current model weights into a fully allocated USD budget."""
from decimal import Decimal, InvalidOperation

from config import CURRENCY
from optimizer import WEIGHT_TOL


def current_plan(current, capital):
    """Apply the full-precision weights, distributing leftover cents by largest remainder."""
    try:
        budget = Decimal(str(capital))
    except InvalidOperation:
        raise ValueError("Enter a USD budget in dollars and cents.") from None
    if not budget.is_finite() or budget <= 0 or budget * 100 != (budget * 100).to_integral_value():
        raise ValueError("Enter a positive USD budget with up to two decimal places.")
    weights = {ticker: Decimal(str(weight)) for ticker, weight in current["weights"].items()}
    if any(not value.is_finite() or value < 0 for value in weights.values()):
        raise ValueError("The current allocation needs valid, nonnegative weights.")
    total = sum(weights.values())
    if abs(total - 1) > Decimal(str(WEIGHT_TOL)):
        raise ValueError("The current weights must sum to 100%.")
    cents = int(budget * 100)
    quotas = {ticker: cents * weight / total for ticker, weight in weights.items()}
    amounts = {ticker: int(quota) for ticker, quota in quotas.items()}
    remainder_order = sorted(weights, key=lambda ticker: quotas[ticker] - amounts[ticker], reverse=True)
    for ticker in remainder_order[:cents - sum(amounts.values())]:
        amounts[ticker] += 1

    meta = current["metadata"]
    equities = sum(weights.get(symbol, 0) for symbol in ("VTI", "VXUS", "VNQ"))
    treasuries = sum(weights.get(symbol, 0) for symbol in ("IEF", "SHY", "TIP"))
    mix = {"stocks": float(round(equities * 100 / total, 3)),
           "bonds": float(round(treasuries * 100 / total, 3))}
    if "GLD" in weights:
        mix["gold"] = float(round(weights["GLD"] * 100 / total, 3))
    return {
        "profile": meta.get("risk_label") or meta["risk_band"],
        "window": [meta["estimation_start"], meta["estimation_end"]],
        "as_of": meta["estimation_end"], "provider": meta["provider"], "method": meta["method"],
        "weights_pct": {ticker: round(float(weight * 100), 3) for ticker, weight in weights.items()},
        "currency": CURRENCY, "capital": float(budget),
        "target_amounts": {ticker: value / 100 for ticker, value in amounts.items()},
        "asset_mix_pct": mix,
        "model": {
            "expected_return_annual_pct": round(float(current["expected_return_annual"]) * 100, 4),
            "volatility_annual_pct": round(float(current["volatility_annual"]) * 100, 4),
        },
        "before_fees": True,
    }
