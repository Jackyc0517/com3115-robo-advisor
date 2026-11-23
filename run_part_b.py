"""Standalone Part B runner: allocations per risk band and a held-out backtest.

Temporary until the Streamlit interface (Part C) calls the same functions.
Prices come from Part A's ``load_prices``; the optimisation uses the estimation
window only and the backtest uses the later test window.
"""

import argparse
import json
from pathlib import Path

import pandas as pd

from backtest import run_backtest
from config import (TICKERS, START, END_EXCLUSIVE, ESTIMATION_END,
                    TEST_START, TEST_END)
from data import load_prices
from optimizer import optimize_portfolio
from risk import BANDS

SETTINGS = {
    'initial_value': 10000,
    'transaction_cost_bps': 10,
    'rebalance': 'buy_and_hold',
    'periods_per_year': 252,
    'risk_free_rate': 0,
}


def run_project(output_dir):
    """Compute weights for every band and evaluate them out of sample."""
    prices = load_prices(TICKERS, START, END_EXCLUSIVE)
    estimation = prices.loc[:ESTIMATION_END]
    test = prices.loc[TEST_START:TEST_END]
    if len(estimation) < 3 or len(test) < 3:
        raise ValueError('Need at least three estimation and test price rows')

    allocation_rows = []
    metric_rows = []
    for band in BANDS:
        result = optimize_portfolio(estimation, band)
        weights = result['weights']
        backtest = run_backtest(test, weights, SETTINGS)
        allocation_rows.append({
            'band': band['band'],
            'label': band['label'],
            'risk_aversion': band['risk_aversion'],
            **{ticker: float(weights[ticker]) for ticker in TICKERS},
            'expected_return_annual': result['expected_return_annual'],
            'volatility_annual': result['volatility_annual'],
            'estimation_start': result['metadata']['estimation_start'],
            'estimation_end': result['metadata']['estimation_end'],
            'n_observations': result['metadata']['n_observations'],
        })
        metric_rows.append({
            'band': band['band'],
            **backtest['metrics'],
            'benchmark_total_return': backtest['benchmark_metrics']['total_return'],
            'benchmark_annualized_volatility': backtest['benchmark_metrics']['annualized_volatility'],
            'benchmark_sharpe_ratio': backtest['benchmark_metrics']['sharpe_ratio'],
            'benchmark_max_drawdown': backtest['benchmark_metrics']['max_drawdown'],
        })

    allocations = pd.DataFrame(allocation_rows)
    metrics = pd.DataFrame(metric_rows)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    allocations.to_csv(output_dir / 'allocations.csv', index=False)
    metrics.to_csv(output_dir / 'metrics.csv', index=False)
    metadata = {
        'allocation_type': 'Part B mean-variance allocations; not equal weight',
        'source': prices.attrs,
        'price_rows': len(prices),
        'estimation_rows': len(estimation),
        'test_rows': len(test),
        'estimation_last_date': str(estimation.index[-1].date()),
        'test_first_close': str(test.index[0].date()),
        'test_last_close': str(test.index[-1].date()),
        'validation_policy': 'Reserved; not used to select weights or constraints.',
        'backtest_settings': SETTINGS,
        'assumptions': {
            'returns': 'simple daily returns, annualised by inferred frequency',
            'mean_estimator': 'sample mean shrunk 50% towards cross-sectional average',
            'constraints': 'long-only, fully invested, 40% per-asset cap',
            'costs': 'transaction costs applied by the backtest, not the optimiser',
        },
    }
    (output_dir / 'run_metadata.json').write_text(
        json.dumps(metadata, indent=2, default=str) + '\n', encoding='utf-8')
    return allocations, metrics, metadata


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='outputs/part_b')
    args = parser.parse_args()
    allocations, metrics, metadata = run_project(args.output)
    print(allocations.to_string(index=False))
    print()
    print(metrics.to_string(index=False))
    print(f"\nReports saved to {Path(args.output).resolve()}")
