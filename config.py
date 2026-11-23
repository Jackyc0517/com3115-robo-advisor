"""Shared proposed settings; team/lecturer confirmation still required."""
TICKERS = ("VTI", "VXUS", "IEF", "SHY")
START = "2015-01-01"
END_EXCLUSIVE = "2026-01-01"
ESTIMATION_END = "2022-12-31"
VALIDATION_END = "2023-12-31"
TEST_START = "2024-01-01"
TEST_END = "2025-12-31"
CURRENCY = "USD"

BACKTEST_SETTINGS = {
    "initial_value": 10000,
    "transaction_cost_bps": 10,
    "rebalance": "buy_and_hold",
    "periods_per_year": 252,
    "risk_free_rate": 0,
}
