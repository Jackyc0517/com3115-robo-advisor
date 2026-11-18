"""Independent small-fixture checks of the Part A execution contract."""
import numpy as np
import pandas as pd
import pytest

from backtest import run_backtest


def prices(values=((10, 20), (20, 20), (10, 40))):
    return pd.DataFrame(values, index=pd.date_range('2024-01-01', periods=len(values)), columns=['A', 'B'], dtype=float)


def test_entry_cost_is_self_financing_not_paid_from_extra_cash():
    result = run_backtest(prices(((10, 20), (10, 20))), pd.Series({'A': .5, 'B': .5}),
                          {'transaction_cost_bps': 100})
    assert result['equity_curve'].tolist() == pytest.approx([10000 / 1.01] * 2)
    assert result['portfolio_returns'].tolist() == pytest.approx([0])
    assert result['benchmark_equity_curve'].equals(result['equity_curve'])


@pytest.mark.parametrize('bps', [0, 100])
def test_daily_rebalances_after_close_with_actual_two_sided_trade_cost(bps):
    # After A doubles, values are (10000, 5000)/(1+c).
    # Returning to equal weights sells and buys equal value: total turnover
    # is 5000/(1+c), so post-trade NAV is (15000-5000*c)/(1+c).
    c = bps / 10000
    p = prices(((10, 20), (20, 20), (20, 20)))
    result = run_backtest(p, pd.Series({'A': .5, 'B': .5}),
                          {'rebalance': 'daily', 'transaction_cost_bps': bps})
    expected = (15000 - 5000*c) / (1+c)
    assert result['equity_curve'].tolist() == pytest.approx([10000/(1+c), expected, expected])
    assert result['portfolio_returns'].tolist() == pytest.approx([.5-.5*c, 0])
    assert result['benchmark_equity_curve'].equals(result['equity_curve'])
    drift = run_backtest(prices(), pd.Series({'A': .5, 'B': .5}), {'rebalance': 'daily'})
    assert drift['equity_curve'].tolist() == pytest.approx([10000, 15000, 18750])


def test_metrics_use_calendar_cagr_sample_volatility_and_initial_capital_peak():
    p = prices(((100, 100), (120, 100), (90, 100)))
    p.index = pd.to_datetime(['2023-01-01', '2023-07-01', '2024-01-01'])
    result = run_backtest(p, pd.Series({'A': 1., 'B': 0.}),
                          {'periods_per_year': 4, 'risk_free_rate': .1})
    m = result['metrics']
    # Actual returns .20, -.25: sample std sqrt(.10125), not a
    # three-observation sample padded with a fabricated initial zero.
    assert m['total_return'] == pytest.approx(-.1)
    assert m['cagr'] == pytest.approx(.9**(365.25/365)-1)
    assert m['annualized_volatility'] == pytest.approx(np.sqrt(.10125)*2)
    assert m['sharpe_ratio'] == pytest.approx((-.025 - (1.1**.25-1))/np.sqrt(.10125)*2)
    assert m['max_drawdown'] == pytest.approx(.25)
    assert isinstance(result['benchmark_metrics'], dict)


@pytest.mark.parametrize('length', [1, 2, 4])
def test_flat_or_insufficient_returns_have_defined_zero_risk_statistics(length):
    p = prices([(10, 20)] * length)
    result = run_backtest(p, pd.Series({'A': .5, 'B': .5}),
                          {'transaction_cost_bps': 100, 'risk_free_rate': .05})
    m = result['metrics']
    assert m['total_return'] == pytest.approx(1/1.01-1)
    assert m['max_drawdown'] == pytest.approx(1-1/1.01)
    assert m['annualized_volatility'] == 0
    assert m['sharpe_ratio'] == 0
    if length == 1:
        assert np.isnan(m['cagr'])
        assert result['portfolio_returns'].empty
    else:
        assert m['cagr'] == pytest.approx((1/1.01)**(365.25/(length-1))-1)


@pytest.mark.parametrize('case', [
    'not_dataframe', 'empty_rows', 'empty_assets', 'nan', 'inf', 'zero',
    'negative', 'text', 'complex', 'bool', 'duplicate_assets', 'duplicate_dates',
    'unsorted', 'timezone', 'not_dates', 'nat',
])
def test_prices_reject_invalid_values_or_labels_locally(case):
    p = prices()
    if case == 'not_dataframe': p = p.to_numpy()
    elif case == 'empty_rows': p = p.iloc[:0]
    elif case == 'empty_assets': p = p.iloc[:, :0]
    elif case in {'nan', 'inf', 'zero', 'negative'}:
        p.iloc[0, 0] = {'nan': np.nan, 'inf': np.inf, 'zero': 0, 'negative': -1}[case]
    elif case == 'text': p = p.astype(str)
    elif case == 'complex': p = p.astype(complex)
    elif case == 'bool': p = p.astype(bool)
    elif case == 'duplicate_assets': p.columns = ['A', 'A']
    elif case == 'duplicate_dates': p.index = pd.DatetimeIndex([p.index[0]] * 3)
    elif case == 'unsorted': p = p.iloc[::-1]
    elif case == 'timezone': p.index = p.index.tz_localize('UTC')
    elif case == 'not_dates': p.index = ['a', 'b', 'c']
    elif case == 'nat': p.index = pd.DatetimeIndex([p.index[0], p.index[1], pd.NaT])
    with pytest.raises(ValueError, match='test_prices'):
        run_backtest(p, pd.Series({'A': .5, 'B': .5}), {})


@pytest.mark.parametrize('w', [
    [.5, .5], {'A': .5, 'B': .5}, pd.Series({'A': 1.}),
    pd.Series({'A': .5, 'C': .5}), pd.Series({'A': .5, 'B': .5, 'C': 0.}),
    pd.Series([.5, .5], index=['A', 'A']), pd.Series({'A': -.1, 'B': 1.1}),
    pd.Series({'A': .6, 'B': .6}), pd.Series({'A': .4, 'B': .4}),
    pd.Series({'A': np.nan, 'B': .5}), pd.Series({'A': np.inf, 'B': .5}),
    pd.Series({'A': '.5', 'B': '.5'}), pd.Series({'A': .5+0j, 'B': .5+0j}),
    pd.Series({'A': True, 'B': False}),
])
def test_weights_require_exact_labeled_long_only_fully_invested_assets(w):
    with pytest.raises(ValueError, match='weights'):
        run_backtest(prices(), w, {})


@pytest.mark.parametrize('settings', [
    None, [], {'typo': 1}, {'rebalance': 'weekly'}, {'rebalance': []},
    {'initial_value': 0}, {'initial_value': -1}, {'initial_value': np.inf},
    {'initial_value': True}, {'initial_value': '100'},
    {'transaction_cost_bps': -1}, {'transaction_cost_bps': 10000},
    {'transaction_cost_bps': np.nan}, {'periods_per_year': 0},
    {'periods_per_year': np.inf}, {'periods_per_year': False},
    {'risk_free_rate': -1}, {'risk_free_rate': np.nan}, {'risk_free_rate': 1j},
])
def test_settings_reject_invalid_or_unknown_values(settings):
    with pytest.raises(ValueError, match='settings'):
        run_backtest(prices(), pd.Series({'A': .5, 'B': .5}), settings)


def test_unequal_weight_daily_cost_satisfies_cash_budget_at_final_close():
    p = prices(((10, 20), (20, 20)))
    w = pd.Series({'A': .75, 'B': .25})
    result = run_backtest(p, w, {'rebalance': 'daily', 'transaction_cost_bps': 100})
    # Initial holdings values are (7500, 2500)/1.01; second pretrade
    # values (15000,2500)/1.01. Target purchases/sales use POST-cost NAV.
    final = (17500 - 12500*.01) / (1-.5*.01) / 1.01
    assert result['equity_curve'].iloc[-1] == pytest.approx(final)
    turnover = abs(.75*final - 15000/1.01) + abs(.25*final - 2500/1.01)
    assert final + .01*turnover == pytest.approx(17500/1.01)
    assert result['metrics']['total_return'] == pytest.approx(final/10000-1)
    # Final date incurs the ordinary scheduled rebalance, not a liquidation.
    assert result['equity_curve'].iloc[-1] > final/1.01


def test_assumptions_document_defaults_and_execution_conventions():
    a = run_backtest(prices(), pd.Series({'A': .5, 'B': .5}), {})['assumptions']
    assert {k: a[k] for k in ['initial_value', 'transaction_cost_bps', 'rebalance',
                             'periods_per_year', 'risk_free_rate']} == {
        'initial_value': 10000, 'transaction_cost_bps': 0, 'rebalance': 'buy_and_hold',
        'periods_per_year': 252, 'risk_free_rate': 0}
    assert a['defaults_status'] == 'proposed; not group-approved'
    assert 'post-cost NAV' in a['cost_convention']
    assert 'first supplied close' in a['execution_timing']
    assert a['forced_final_liquidation'] is False
    assert a['fractional_shares'] is True


def test_buy_hold_begins_at_first_close_and_drifts():
    result = run_backtest(prices(), pd.Series({'B': .25, 'A': .75}), {})
    assert result['equity_curve'].tolist() == pytest.approx([10000, 17500, 12500])
    assert result['portfolio_returns'].index.equals(prices().index[1:])
    assert result['portfolio_returns'].tolist() == pytest.approx([.75, -2/7])
    assert result['benchmark_equity_curve'].tolist() == pytest.approx([10000, 15000, 15000])
    assert result['benchmark_returns'].tolist() == pytest.approx([.5, 0])
    assert result['assumptions']['rebalance'] == 'buy_and_hold'
