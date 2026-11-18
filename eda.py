"""Exploratory summaries only. Never use full-sample EDA to fit an optimizer."""

import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np

from data import validate_prices


ANNUALIZATION = 252


def summarize_prices(prices):
    """Return daily returns, sample statistics, correlation, flags and metadata.

    At least three price rows are required for sample statistics. Pearson
    correlation for constant-return assets remains undefined (NaN).
    The caller selects the estimation window before calling. Arithmetic mean
    annualization is mean * 252, not CAGR. Volatility uses sample std (ddof=1).
    The initial undefined return is excluded; no other rows are removed.
    Absolute daily returns above 10% are flagged for investigation, not removed.
    """
    prices = validate_prices(prices)
    if len(prices) < 3:
        raise ValueError('EDA needs at least three price rows for sample statistics')
    with np.errstate(over='ignore', invalid='ignore', divide='ignore'):
        returns = prices.pct_change(fill_method=None).iloc[1:]
    if not np.isfinite(returns.to_numpy(dtype=float)).all():
        raise ValueError('daily returns must be finite')
    stats = returns.describe().T
    stats['annualized_mean'] = returns.mean() * ANNUALIZATION
    stats['annualized_volatility'] = returns.std(ddof=1) * np.sqrt(ANNUALIZATION)
    return {
        'daily_returns': returns,
        'descriptive_stats': stats,
        'correlation': returns.corr(),
        'extreme_returns': returns.abs().gt(0.1),
        'metadata': {
            'annualization': ANNUALIZATION,
            'purpose': 'estimation-only EDA; not optimizer input',
            'extreme_return_policy': 'abs(return) > 0.1: investigate, do not remove',
        },
    }


def save_eda(prices, output_dir):
    """Write five CSVs, four PNGs and metadata; return name-to-Path mapping.

    Pass only the intended estimation window. Existing named outputs are
    overwritten. Files are reports, never fitted parameters or optimizer input.
    Figures use Agg directly and are not registered with pyplot.
    """
    summary = summarize_prices(prices)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    tables = {'prices': prices, **{key: summary[key] for key in (
        'daily_returns', 'descriptive_stats', 'correlation', 'extreme_returns')}}
    for name, table in tables.items():
        paths[name] = output_dir / f'{name}.csv'
        table.to_csv(paths[name])

    metadata = {
        **summary['metadata'],
        'source': dict(prices.attrs),
        'start': prices.index.min().strftime('%Y-%m-%d'),
        'last_date': prices.index.max().strftime('%Y-%m-%d'),
        'price_rows': len(prices),
        'return_rows': len(summary['daily_returns']),
        'tickers': list(prices.columns),
        'mean_policy': 'arithmetic daily mean * 252; not CAGR or a forecast',
        'volatility_policy': 'sample standard deviation (ddof=1) * sqrt(252)',
        'correlation_policy': 'Pearson; undefined for constant-return assets, retained as NaN',
        'missing_policy': 'reject missing prices; exclude only initial undefined return',
    }
    paths['metadata'] = output_dir / 'metadata.json'
    paths['metadata'].write_text(json.dumps(metadata, indent=2, default=str) + '\n',
                                 encoding='utf-8')

    chart_tables = {
        'normalized_prices': prices / prices.iloc[0],
        'daily_returns': summary['daily_returns'],
    }
    for name, table in chart_tables.items():
        figure = Figure(figsize=(10, 5))
        FigureCanvasAgg(figure)
        try:
            axis = figure.subplots()
            for ticker in table.columns:
                axis.plot(table.index, table[ticker], label=ticker)
            axis.set_title(f'Estimation-only EDA: {name.replace("_", " ")}')
            axis.set_ylabel('Growth of 1' if name == 'normalized_prices' else 'Daily simple return')
            axis.legend()
            figure.tight_layout()
            key = f'{name}_chart'
            paths[key] = output_dir / f'{name}.png'
            figure.savefig(paths[key], dpi=140)
        finally:
            figure.clear()

    figure = Figure(figsize=(6, 5))
    FigureCanvasAgg(figure)
    try:
        axis = figure.subplots()
        correlation = summary['correlation']
        image = axis.imshow(correlation.to_numpy(), vmin=-1, vmax=1, cmap='coolwarm')
        axis.set_xticks(range(len(correlation)), labels=correlation.columns)
        axis.set_yticks(range(len(correlation)), labels=correlation.index)
        axis.set_title('Estimation-only daily return correlation')
        figure.colorbar(image, ax=axis)
        figure.tight_layout()
        paths['correlation_chart'] = output_dir / 'correlation.png'
        figure.savefig(paths['correlation_chart'], dpi=140)
    finally:
        figure.clear()
    figure = Figure(figsize=(10, 6))
    FigureCanvasAgg(figure)
    axes = figure.subplots(len(prices.columns), 1, squeeze=False)
    for axis, ticker in zip(axes[:, 0], prices.columns):
        axis.hist(summary['daily_returns'][ticker], bins=50)
        axis.set_title(f'{ticker}: estimation-period daily return distribution')
        axis.set_xlabel('Daily simple return')
        axis.set_ylabel('Frequency')
    figure.tight_layout()
    paths['return_distribution_chart'] = output_dir / 'return_distribution.png'
    figure.savefig(paths['return_distribution_chart'], dpi=140)
    figure.clear()
    return paths
