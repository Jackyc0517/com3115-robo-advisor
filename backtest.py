"""Close-to-close, long-only portfolio backtesting."""
from collections.abc import Mapping
from numbers import Real

import numpy as np
import pandas as pd


def run_backtest(test_prices, weights, settings):
    """Run a fully invested, long-only close-to-close simulation.

    ``test_prices`` is a nonempty numeric DataFrame with unique asset columns
    and strictly increasing, unique, timezone-naive DatetimeIndex entries.
    Prices must be finite and positive; no cleaning or external data is used.
    ``weights`` must be a labeled Series with exactly those assets (any order),
    finite nonnegative values and sum one within absolute tolerance 1e-10.
    Only that tolerance-sized floating-point sum error is normalized away.

    ``settings`` is a mapping of the five documented defaults below; unknown
    keys are rejected. Initial capital and periods/year must be positive,
    costs must be in [0, 10000) bps, annual effective risk-free rate > -1,
    and rebalance must be ``buy_and_hold`` or ``daily``.

    Returns equity Series on all supplied dates, return Series on dates after
    entry (no padded zero), metrics dictionaries, and explicit assumptions,
    for both the requested allocation and an equal-weight benchmark. Returns
    are fractional, not percentages. The first equity includes the entry fee;
    total return and drawdown use the original capital as their baseline.

    Trades occur at supplied closes with fractional shares and zero cash
    after trading. Fees are charged on actual buy PLUS sell dollars. Solving
    V + c*sum(abs(w*V - marked_holdings)) = pretrade_NAV determines affordable
    post-cost NAV, rather than deducting an approximate weight-change fee.
    Rebalancing at the final supplied close is ordinary scheduled trading;
    there is no forced liquidation. Full metric conventions are returned in
    ``assumptions['metric_convention']``.
    """
    if not isinstance(test_prices, pd.DataFrame) or test_prices.empty:
        raise ValueError('test_prices must be a nonempty DataFrame')
    dates = test_prices.index
    if (not isinstance(dates, pd.DatetimeIndex) or dates.tz is not None
            or dates.hasnans or not dates.is_unique or not dates.is_monotonic_increasing):
        raise ValueError('test_prices must have unique sorted timezone-naive dates')
    if not test_prices.columns.is_unique:
        raise ValueError('test_prices asset labels must be unique')
    if any(not pd.api.types.is_numeric_dtype(dtype)
           or pd.api.types.is_bool_dtype(dtype)
           or pd.api.types.is_complex_dtype(dtype) for dtype in test_prices.dtypes):
        raise ValueError('test_prices must contain real numeric prices')
    price_values = test_prices.to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(price_values).all() or (price_values <= 0).any():
        raise ValueError('test_prices must be finite and strictly positive')

    if (not isinstance(weights, pd.Series) or not weights.index.is_unique
            or len(weights) != len(test_prices.columns)
            or not test_prices.columns.isin(weights.index).all()):
        raise ValueError('weights must be a Series with exactly the test_prices assets')
    if (not pd.api.types.is_numeric_dtype(weights.dtype)
            or pd.api.types.is_bool_dtype(weights.dtype)
            or pd.api.types.is_complex_dtype(weights.dtype)):
        raise ValueError('weights must be real numeric values')
    weight_values = weights.to_numpy(dtype=float, na_value=np.nan)
    if (not np.isfinite(weight_values).all() or (weight_values < 0).any()
            or not np.isclose(weight_values.sum(), 1.0, rtol=0, atol=1e-10)):
        raise ValueError('weights must be finite, nonnegative and sum to one')
    # Only absorb floating point sum noise; never silently fix a bad allocation.
    weights = weights.astype(float) / weight_values.sum()

    options = {'initial_value': 10000, 'transaction_cost_bps': 0,
               'rebalance': 'buy_and_hold', 'periods_per_year': 252,
               'risk_free_rate': 0}
    if not isinstance(settings, Mapping) or set(settings) - set(options):
        raise ValueError('settings must be a mapping containing only supported keys')
    options.update(settings)
    for key in ('initial_value', 'transaction_cost_bps', 'periods_per_year', 'risk_free_rate'):
        value = options[key]
        if not isinstance(value, Real) or isinstance(value, (bool, np.bool_)) or not np.isfinite(value):
            raise ValueError(f'settings {key} must be a finite real number')
    if options['initial_value'] <= 0 or options['periods_per_year'] <= 0:
        raise ValueError('settings initial_value and periods_per_year must be positive')
    if not 0 <= options['transaction_cost_bps'] < 10000:
        raise ValueError('settings transaction_cost_bps must be in [0, 10000)')
    if options['risk_free_rate'] <= -1:
        raise ValueError('settings risk_free_rate must exceed -1')
    if options['rebalance'] not in ('buy_and_hold', 'daily'):
        raise ValueError('settings rebalance must be buy_and_hold or daily')

    def simulate(target):
        rate = options['transaction_cost_bps'] / 10000
        target_values = target.to_numpy(dtype=float)
        holdings = options['initial_value'] / (1 + rate) * target_values / price_values[0]
        values = [options['initial_value'] / (1 + rate)]
        for close in price_values[1:]:
            marked = holdings * close
            nav = float(marked.sum())
            if options['rebalance'] == 'daily':
                # Solve post-trade NAV + cost of actual trades = pre-trade NAV.
                low, high = 0.0, nav
                for _ in range(80):
                    mid = (low + high) / 2
                    cost = rate * np.abs(target_values * mid - marked).sum()
                    if mid + cost > nav:
                        high = mid
                    else:
                        low = mid
                nav = (low + high) / 2
                holdings = target_values * nav / close
            values.append(nav)
        equity = pd.Series(values, index=test_prices.index, dtype=float)
        return equity, equity.pct_change().iloc[1:]

    def metrics(equity, returns):
        initial = options['initial_value']
        ratio = float(equity.iloc[-1] / initial)
        elapsed_days = (equity.index[-1] - equity.index[0]).total_seconds() / 86400
        std = float(returns.std(ddof=1)) if len(returns) > 1 else 0.0
        # Numerical roundoff in a constant-return series is not economic risk.
        if std < 1e-14:
            std = 0.0
        periods = options['periods_per_year']
        rf_period = (1 + options['risk_free_rate']) ** (1 / periods) - 1
        peaks = np.maximum.accumulate(np.r_[initial, equity.to_numpy()])[1:]
        return {
            'total_return': ratio - 1,
            'cagr': ratio ** (365.25 / elapsed_days) - 1 if elapsed_days > 0 else float('nan'),
            'annualized_volatility': std * np.sqrt(periods),
            'sharpe_ratio': (float(returns.mean()) - rf_period) / std * np.sqrt(periods) if std else 0.0,
            'max_drawdown': float(np.max(1 - equity.to_numpy() / peaks)),
        }

    equity, returns = simulate(weights.reindex(test_prices.columns))
    benchmark, benchmark_returns = simulate(pd.Series(1 / len(weights), index=test_prices.columns))
    assumptions = dict(options)
    assumptions.update({
        'defaults_status': 'proposed; not group-approved',
        'execution_timing': (
            'Allocate after the first supplied close; first return is at the next supplied close. '
            'Daily rebalancing is after each later supplied close, including the final close; '
            'buy_and_hold leaves share counts unchanged.'),
        'cost_convention': (
            'c = transaction_cost_bps / 10000; fee = c * sum(abs(actual traded dollar values)), '
            'charging buys and sells (not half-turnover). Initial invested NAV = capital/(1+c). '
            'At rebalance solve post-cost NAV V + c*sum(abs(w*V - marked holdings)) = pretrade NAV. '
            'Fractional holdings and zero residual cash make this self-financing to floating-point precision.'),
        'forced_final_liquidation': False,
        'fractional_shares': True,
        'cash_policy': 'Fully invested after costs; no borrowing, cash interest, shorts or leverage.',
        'price_policy': 'Supplied prices only; no filling, resampling, FX, dividend or split adjustments inside this function.',
        'benchmark_policy': 'Equal weights over all supplied assets; identical execution timing, rebalancing and fees.',
        'metric_convention': (
            'Total return and drawdown include entry cost relative to initial capital. '
            'CAGR uses elapsed calendar seconds / (86400*365.25); one-date CAGR is NaN. '
            'Return observations exclude the initial date; entry cost is not a fabricated periodic return. '
            'Annualized volatility uses sample std (ddof=1) times sqrt(periods_per_year). '
            'Sharpe uses mean periodic return minus ((1+annual risk_free_rate)**(1/periods_per_year)-1), '
            'divided by sample std times sqrt(periods_per_year). Risk-free rate affects Sharpe only. '
            'Fewer than two returns or std < 1e-14 gives zero volatility and zero Sharpe. '
            'Drawdown is a positive peak-to-trough loss magnitude. '
            'Each adjacent supplied close is one statistical period, even across calendar gaps.'),
        'weight_sum_tolerance': 1e-10,
    })
    return {'equity_curve': equity, 'portfolio_returns': returns,
            'benchmark_equity_curve': benchmark, 'benchmark_returns': benchmark_returns,
            'metrics': metrics(equity, returns),
            'benchmark_metrics': metrics(benchmark, benchmark_returns),
            'assumptions': assumptions}
