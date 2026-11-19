"""Part A tests use synthetic fixtures, not market observations."""
import importlib
import json

import numpy as np
import pandas as pd
import pytest

import data
from data import save_eda
from backtest import run_backtest


def sample_prices():
    return pd.DataFrame({'VTI': [100., 102., 101.], 'IEF': [90., 91., 92.]},
                        index=pd.date_range('2020-01-02', periods=3))


@pytest.mark.parametrize('tickers', [[], 'VTI', ['VTI', 'VTI'], [' vti'], ['VTI '],
                                      ['vti'], [''], [None], ['VTI,IEF'], ['VTI IEF'],
                                      ['VTI', 12]])
def test_invalid_tickers_fail_before_download(monkeypatch, tickers):
    def forbidden(**kwargs):
        pytest.fail('Invalid input must not access the network')
    monkeypatch.setattr('yfinance.download', forbidden)
    with pytest.raises(ValueError, match='ticker'):
        data.load_prices(tickers, '2020-01-01', '2020-01-06')


@pytest.mark.parametrize('start,end', [('bad', '2020-01-06'),
    ('2020-01-06', '2020-01-06'), ('2020-01-07', '2020-01-06'),
    (None, '2020-01-06'), ('2020-01-01', pd.NaT),
    ('2020-01-01T01:00:00', '2020-01-06'),
    ('2020-01-01T00:00:00Z', '2020-01-06')])
def test_invalid_dates_fail_before_download(monkeypatch, start, end):
    def forbidden(**kwargs):
        pytest.fail('Invalid input must not access the network')
    monkeypatch.setattr('yfinance.download', forbidden)
    with pytest.raises(ValueError, match='date'):
        data.load_prices(['VTI'], start, end)


@pytest.mark.parametrize('bad', [np.nan, np.inf, -np.inf, 0., -1., '100', True, 1j])
def test_reject_invalid_price_cells(monkeypatch, bad):
    prices = sample_prices()
    if isinstance(bad, (str, bool, complex)):
        prices = prices.astype(object)
    prices.iloc[0, 0] = bad
    monkeypatch.setattr('yfinance.download', lambda **kwargs: pd.concat({'Close': prices}, axis=1))
    with pytest.raises(ValueError, match='price'):
        data.load_prices(['VTI', 'IEF'], '2020-01-01', '2020-01-06')


@pytest.mark.parametrize('problem', ['empty', 'duplicate', 'nat', 'before', 'end', 'missing'])
def test_reject_invalid_download(monkeypatch, problem):
    prices = sample_prices()
    if problem == 'empty':
        prices = prices.iloc[:0]
    elif problem == 'duplicate':
        prices.index = pd.to_datetime(['2020-01-02', '2020-01-02', '2020-01-04'])
    elif problem == 'nat':
        prices.index = pd.to_datetime(['2020-01-02', None, '2020-01-04'])
    elif problem == 'before':
        prices.index = pd.date_range('2019-12-31', periods=3)
    elif problem == 'end':
        prices.index = pd.date_range('2020-01-04', periods=3)
    elif problem == 'missing':
        prices = prices.drop(columns='IEF')
    monkeypatch.setattr('yfinance.download', lambda **kwargs: pd.concat({'Close': prices}, axis=1))
    with pytest.raises(ValueError):
        data.load_prices(['VTI', 'IEF'], '2020-01-01', '2020-01-06')


def test_validate_prices_is_reusable_without_mutating_input():
    original = sample_prices()
    result = data.validate_prices(original)
    pd.testing.assert_frame_equal(result, original)
    assert result is not original
    with pytest.raises(ValueError):
        data.validate_prices(original.iloc[::-1])
    with pytest.raises(ValueError):
        data.validate_prices(original.set_axis(['a', 'b', 'c']))
    with pytest.raises(ValueError):
        data.validate_prices(original.set_axis(original.index.tz_localize('UTC')))
    with pytest.raises(ValueError):
        data.validate_prices(original.set_axis(['VTI', 'VTI'], axis=1))


@pytest.mark.parametrize('layout', ['ticker_first', 'single_flat', 'timezone'])
def test_supported_download_layouts(monkeypatch, layout):
    prices = sample_prices()
    tickers = ['VTI', 'IEF']
    raw = pd.concat({'Close': prices}, axis=1)
    if layout == 'ticker_first':
        raw = raw.swaplevel(axis=1)
    elif layout == 'single_flat':
        tickers = ['VTI']
        raw = prices[['VTI']].rename(columns={'VTI': 'Close'})
    elif layout == 'timezone':
        raw.index = raw.index.tz_localize('America/New_York')
    monkeypatch.setattr('yfinance.download', lambda **kwargs: raw)
    result = data.load_prices(tickers, '2020-01-01', '2020-01-06')
    pd.testing.assert_frame_equal(result, sample_prices()[tickers], check_freq=False)


@pytest.mark.parametrize('problem', ['not_frame', 'empty_frame', 'no_close', 'flat_multi',
                                     'duplicate_column', 'three_levels', 'ambiguous'])
def test_unsupported_download_layouts_fail_closed(monkeypatch, problem):
    raw = pd.concat({'Close': sample_prices()}, axis=1)
    if problem == 'not_frame':
        raw = None
    elif problem == 'empty_frame':
        raw = pd.DataFrame()
    elif problem == 'no_close':
        raw = pd.concat({'Adj Close': sample_prices()}, axis=1)
    elif problem == 'flat_multi':
        raw = sample_prices()
    elif problem == 'duplicate_column':
        raw = pd.concat([raw, raw], axis=1)
    elif problem == 'three_levels':
        raw = pd.concat({'outer': raw}, axis=1)
    elif problem == 'ambiguous':
        raw.columns = pd.MultiIndex.from_tuples([('Close', 'Close'), ('Close', 'IEF')])
    monkeypatch.setattr('yfinance.download', lambda **kwargs: raw)
    with pytest.raises(ValueError):
        data.load_prices(['VTI', 'IEF'], '2020-01-01', '2020-01-06')


def test_network_error_has_no_fallback(monkeypatch):
    def failed(**kwargs):
        raise OSError('offline')
    monkeypatch.setattr('yfinance.download', failed)
    with pytest.raises(RuntimeError, match='download'):
        data.load_prices(['VTI'], '2020-01-01', '2020-01-06')


def test_load_adjusted_close_in_requested_order(monkeypatch):
    prices = sample_prices().iloc[::-1]
    raw = pd.concat({'Close': prices, 'Open': prices * 2}, axis=1)
    calls = {}

    def download(**kwargs):
        calls.update(kwargs)
        return raw

    monkeypatch.setattr('yfinance.download', download)
    result = data.load_prices(['IEF', 'VTI'], '2020-01-01', '2020-01-06')
    pd.testing.assert_frame_equal(result, sample_prices()[['IEF', 'VTI']])
    assert calls['auto_adjust'] is True
    assert calls['start'] == '2020-01-01'
    assert calls['end'] == '2020-01-06'
    assert result.attrs['provider'] == 'Yahoo Finance via yfinance'
    assert pd.Timestamp(result.attrs['retrieved_at']).tzname() == 'UTC'
    assert result.attrs['currency'] == 'USD (assumed; not verified)'
    assert 'reject' in result.attrs['missing_policy']
    assert 'auto_adjust=True' in result.attrs['adjustment']



def prices_fixture():
    return pd.DataFrame({'VTI': [100., 105., 84., 85.], 'IEF': [90., 91., 92., 93.]},
                        index=pd.date_range('2020-01-02', periods=4))


@pytest.mark.parametrize('problem', ['too_short', 'missing', 'unsorted', 'overflow'])
def test_eda_rejects_invalid_estimation_data(problem):
    eda = importlib.import_module('data')
    prices = prices_fixture()
    if problem == 'too_short':
        prices = prices.iloc[:2]
    elif problem == 'missing':
        prices.iloc[1, 0] = np.nan
    elif problem == 'unsorted':
        prices = prices.iloc[::-1]
    elif problem == 'overflow':
        prices.iloc[0, 0] = 1e-300
        prices.iloc[1, 0] = 1e300
    with pytest.raises(ValueError):
        eda.summarize_prices(prices)


def test_save_eda_writes_csvs_charts_and_metadata(tmp_path):
    import json
    import matplotlib
    import matplotlib.pyplot as plt
    eda = importlib.import_module('data')
    prices = prices_fixture()
    prices.attrs['provider'] = 'fixture, not live data'
    before = plt.get_fignums()
    output = tmp_path / 'eda'
    paths = eda.save_eda(prices, output)
    expected = {'prices.csv', 'daily_returns.csv', 'descriptive_stats.csv',
                'correlation.csv', 'extreme_returns.csv', 'metadata.json',
                'normalized_prices.png', 'daily_returns.png', 'correlation.png',
                'return_distribution.png'}
    assert {path.name for path in paths.values()} == expected
    assert {path.name for path in output.iterdir()} == expected
    assert all(path.stat().st_size > 0 for path in paths.values())
    for path in paths.values():
        if path.suffix == '.png':
            assert path.read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
    assert 'agg' == matplotlib.get_backend().lower()
    assert plt.get_fignums() == before
    pd.testing.assert_frame_equal(
        pd.read_csv(paths['daily_returns'], index_col=0, parse_dates=True),
        prices.pct_change(fill_method=None).iloc[1:], check_freq=False)
    metadata = json.loads(paths['metadata'].read_text())
    assert metadata['source']['provider'] == 'fixture, not live data'
    assert metadata['purpose'] == 'estimation-only EDA; not optimizer input'
    assert metadata['start'] == '2020-01-02'
    assert metadata['last_date'] == '2020-01-05'
    assert 'undefined' in metadata['correlation_policy']


def test_save_eda_validates_before_creating_outputs(tmp_path):
    eda = importlib.import_module('data')
    output = tmp_path / 'invalid'
    with pytest.raises(ValueError):
        eda.save_eda(prices_fixture().iloc[:1], output)
    assert not output.exists()


def test_summarize_prices_has_estimation_only_statistics():
    eda = importlib.import_module('data')
    prices = prices_fixture()
    original = prices.copy(deep=True)
    result = eda.summarize_prices(prices)
    returns = prices.pct_change(fill_method=None).iloc[1:]
    pd.testing.assert_frame_equal(result['daily_returns'], returns)
    pd.testing.assert_frame_equal(result['correlation'], returns.corr())
    stats = result['descriptive_stats']
    for ticker in prices.columns:
        assert stats.loc[ticker, 'count'] == 3
        assert stats.loc[ticker, 'mean'] == pytest.approx(returns[ticker].mean())
        assert stats.loc[ticker, 'std'] == pytest.approx(returns[ticker].std(ddof=1))
        assert stats.loc[ticker, 'annualized_mean'] == pytest.approx(returns[ticker].mean() * 252)
        assert stats.loc[ticker, 'annualized_volatility'] == pytest.approx(returns[ticker].std(ddof=1) * np.sqrt(252))
    flags = result['extreme_returns']
    pd.testing.assert_frame_equal(flags, returns.abs().gt(0.1))
    assert flags.loc['2020-01-04', 'VTI']
    assert result['metadata']['annualization'] == 252
    assert result['metadata']['purpose'] == 'estimation-only EDA; not optimizer input'
    assert 'investigate' in result['metadata']['extreme_return_policy']
    pd.testing.assert_frame_equal(prices, original)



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



def test_eda_exports_return_distribution(tmp_path):
    prices = pd.DataFrame({'VTI': [100., 102., 101., 103.]},
                          index=pd.date_range('2022-01-03', periods=4, freq='B'))
    paths = save_eda(prices, tmp_path)
    assert paths['return_distribution_chart'].is_file()
    assert paths['return_distribution_chart'].stat().st_size > 0



def test_pipeline_exports_reports_without_using_test_prices_for_eda(monkeypatch, tmp_path):
    import run_part_a

    dates = pd.to_datetime([
        '2022-12-27', '2022-12-28', '2022-12-29',
        '2023-12-29', '2024-01-02', '2024-01-03', '2025-12-31',
    ])
    prices = pd.DataFrame(
        {ticker: [100., 101., 99., 102., 103., 104., 105.]
         for ticker in run_part_a.TICKERS}, index=dates,
    )
    prices.index.name = 'Date'
    prices.attrs['provider'] = 'synthetic test fixture'
    monkeypatch.setattr(run_part_a, 'load_prices', lambda *args: prices.copy())
    run_part_a.run_project(tmp_path)

    eda = pd.read_csv(tmp_path / 'eda' / 'prices.csv', index_col=0, parse_dates=True)
    assert eda.index.max() <= pd.Timestamp(run_part_a.ESTIMATION_END)
    equity = pd.read_csv(tmp_path / 'equity.csv', index_col=0, parse_dates=True)
    assert equity.index.min() >= pd.Timestamp(run_part_a.TEST_START)
    assert list(equity.columns) == ['portfolio', 'equal_weight_benchmark']
    pd.testing.assert_series_equal(equity.iloc[:, 0], equity.iloc[:, 1], check_names=False)
    report = json.loads((tmp_path / 'run_metadata.json').read_text())
    assert report['allocation_type'] == 'equal-weight plumbing demonstration; not MPT'
    assert report['validation_rows'] == 1
    assert (tmp_path / 'equity.png').is_file()
    assert (tmp_path / 'metrics.csv').is_file()

