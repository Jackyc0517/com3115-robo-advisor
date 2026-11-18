"""Run Part A with real prices and an explicitly equal-weight demonstration."""
import argparse
import json
from pathlib import Path

import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from backtest import run_backtest
from config import (TICKERS, START, END_EXCLUSIVE, ESTIMATION_END,
                    VALIDATION_END, TEST_START, TEST_END)
from data import load_prices
from eda import save_eda


def run_project(output_dir):
    """Export estimation-only EDA and a held-out equal-weight pipeline check.

    Existing named reports are overwritten. This is not an MPT strategy result:
    the allocation is fixed in advance and matches the benchmark by design.
    The validation period is reserved, not used to select these weights.
    """
    prices = load_prices(TICKERS, START, END_EXCLUSIVE)
    estimation = prices.loc[:ESTIMATION_END]
    validation = prices.loc[
        (prices.index > pd.Timestamp(ESTIMATION_END))
        & (prices.index <= pd.Timestamp(VALIDATION_END))
    ]
    test = prices.loc[TEST_START:TEST_END]
    if len(estimation) < 3 or len(test) < 3:
        raise ValueError('Need at least three estimation and test price rows')

    weights = pd.Series(1 / len(TICKERS), index=TICKERS, name='weight')
    settings = {'initial_value': 10000, 'transaction_cost_bps': 10,
                'rebalance': 'buy_and_hold', 'periods_per_year': 252,
                'risk_free_rate': 0}
    result = run_backtest(test, weights, settings)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    save_eda(estimation, output_dir / 'eda')
    prices.to_csv(output_dir / 'prices.csv')
    weights.to_csv(output_dir / 'weights.csv')
    equity = pd.concat([result['equity_curve'], result['benchmark_equity_curve']], axis=1)
    equity.columns = ['portfolio', 'equal_weight_benchmark']
    equity.to_csv(output_dir / 'equity.csv')
    returns = pd.concat([result['portfolio_returns'], result['benchmark_returns']], axis=1)
    returns.columns = equity.columns
    returns.to_csv(output_dir / 'returns.csv')
    metrics = pd.DataFrame({'portfolio': result['metrics'],
                            'equal_weight_benchmark': result['benchmark_metrics']})
    metrics.to_csv(output_dir / 'metrics.csv')
    report = {
        'allocation_type': 'equal-weight plumbing demonstration; not MPT',
        'source': prices.attrs,
        'price_rows': len(prices), 'estimation_rows': len(estimation),
        'validation_rows': len(validation), 'test_rows': len(test),
        'estimation_last_date': str(estimation.index[-1].date()),
        'test_first_close': str(test.index[0].date()),
        'test_last_close': str(test.index[-1].date()),
        'test_boundary': 'Enter at first test close; preceding-close-to-entry return excluded.',
        'validation_policy': 'Reserved; not used for this fixed allocation demonstration.',
        'assumptions': result['assumptions'],
    }
    (output_dir / 'run_metadata.json').write_text(
        json.dumps(report, indent=2, default=str) + '\n', encoding='utf-8')
    figure = Figure(figsize=(10, 5))
    FigureCanvasAgg(figure)
    axis = figure.subplots()
    for column in equity:
        axis.plot(equity.index, equity[column], label=column)
    axis.set_title('Held-out equal-weight demonstration (not MPT; curves overlap)')
    axis.set_ylabel('Portfolio value (assumed USD)')
    axis.legend()
    figure.tight_layout()
    figure.savefig(output_dir / 'equity.png', dpi=140)
    figure.clear()
    return report, metrics


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='outputs/part_a')
    args = parser.parse_args()
    report, metrics = run_project(args.output)
    print(json.dumps(report, indent=2, default=str))
    print(metrics.to_string())
    print(f'Reports saved to {Path(args.output).resolve()}')
