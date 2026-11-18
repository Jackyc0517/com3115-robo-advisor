"""Deterministic tests; downloaded fixtures are not live market results."""

import numpy as np
import pandas as pd
import pytest

import data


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
