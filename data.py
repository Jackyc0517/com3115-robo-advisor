"""Adjusted daily prices, validation and estimation-period exploratory analysis."""

from datetime import date, datetime, timezone
import json
from pathlib import Path
import re

import matplotlib
matplotlib.use('Agg')
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np
import pandas as pd
import yfinance as yf


def _validate_tickers(tickers):
    # Require explicit uppercase Yahoo-style symbols, never silently repair tokens.
    if not isinstance(tickers, (list, tuple)) or not tickers:
        raise ValueError('tickers must be a nonempty list or tuple')
    if any(not isinstance(t, str) or not re.fullmatch(r'[A-Z0-9^][A-Z0-9.^=-]*', t)
           for t in tickers):
        raise ValueError('ticker tokens must be uppercase symbols without spaces')
    if len(set(tickers)) != len(tickers):
        raise ValueError('ticker tokens must be unique')
    return list(tickers)


def _date(value):
    if not isinstance(value, (str, date, datetime, pd.Timestamp)):
        raise ValueError('date must be a date string or date object')
    try:
        value = pd.Timestamp(value)
    except (TypeError, ValueError) as error:
        raise ValueError('invalid date') from error
    if pd.isna(value) or value.tz is not None or value != value.normalize():
        raise ValueError('date must be timezone-naive midnight')
    return value


def validate_prices(prices, tickers=None, start=None, end=None):
    """Return a validated copy; reject rather than fill, sort, or drop bad data.

    The index must be sorted, unique, timezone-naive daily dates. Optional
    tickers require the exact order. Optional bounds use [start, end).
    Missing trading dates cannot be identified without an exchange calendar;
    this function checks missing cells, not an assumed weekday calendar.
    """
    if not isinstance(prices, pd.DataFrame) or prices.empty:
        raise ValueError('prices must be a nonempty DataFrame')
    index = prices.index
    if not isinstance(index, pd.DatetimeIndex) or index.tz is not None:
        raise ValueError('prices need a timezone-naive DatetimeIndex')
    if index.hasnans or not index.is_unique or not index.is_monotonic_increasing:
        raise ValueError('price dates must be valid, sorted and unique')
    if not index.equals(index.normalize()):
        raise ValueError('price dates must be daily midnight values')
    _validate_tickers(list(prices.columns))
    if tickers is not None and list(prices.columns) != _validate_tickers(tickers):
        raise ValueError('price columns must match requested tickers in order')
    if start is not None and index.min() < _date(start):
        raise ValueError('price date precedes requested start date')
    if end is not None and index.max() >= _date(end):
        raise ValueError('price date reaches or exceeds exclusive end date')
    if any(not pd.api.types.is_numeric_dtype(dtype)
           or pd.api.types.is_bool_dtype(dtype)
           or pd.api.types.is_complex_dtype(dtype) for dtype in prices.dtypes):
        raise ValueError('prices must be real numeric values, not strings or booleans')
    values = prices.to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(values).all() or (values <= 0).any():
        raise ValueError('prices must be finite, strictly positive and not missing')
    return prices.copy()


def load_prices(tickers, start, end):
    """Download adjusted Close in requested asset order, with source metadata."""
    tickers = _validate_tickers(tickers)
    start, end = _date(start), _date(end)
    if start >= end:
        raise ValueError('start date must be earlier than end date')
    try:
        raw = yf.download(
            tickers=tickers, start=start.strftime('%Y-%m-%d'),
            end=end.strftime('%Y-%m-%d'), auto_adjust=True,
            progress=False, threads=False,
        )
    except Exception as error:
        raise RuntimeError('price download failed; no fallback was used') from error
    if not isinstance(raw, pd.DataFrame) or raw.empty:
        raise ValueError('price download is empty or not a DataFrame')
    if not raw.columns.is_unique:
        raise ValueError('download has duplicate price columns')
    if isinstance(raw.columns, pd.MultiIndex):
        if raw.columns.nlevels != 2:
            raise ValueError('expected two yfinance column levels')
        close_levels = [level for level in range(2)
                        if 'Close' in raw.columns.get_level_values(level)]
        if len(close_levels) != 1:
            raise ValueError('download needs one unambiguous Close field level')
        prices = raw.xs('Close', axis=1, level=close_levels[0]).copy()
    else:
        if len(tickers) != 1 or 'Close' not in raw.columns:
            raise ValueError('flat OHLC columns require one ticker and Close')
        prices = raw[['Close']].rename(columns={'Close': tickers[0]}).copy()
    if isinstance(prices.index, pd.DatetimeIndex) and prices.index.tz is not None:
        # Preserve the exchange-local trading date, not the UTC calendar date.
        prices.index = prices.index.tz_localize(None)
    missing = [ticker for ticker in tickers if ticker not in prices.columns]
    if missing:
        raise ValueError(f'missing requested ticker assets: {missing}')
    prices = validate_prices(prices[tickers].sort_index(), tickers, start, end)
    prices.attrs.update(
        provider='Yahoo Finance via yfinance',
        retrieved_at=datetime.now(timezone.utc).isoformat(),
        adjustment='Adjusted Close from auto_adjust=True (splits and dividends)',
        currency='USD (assumed; not verified)',
        missing_policy='reject missing observations; no fill or row deletion',
    )
    return prices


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
