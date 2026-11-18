"""EDA uses deterministic fixtures, not fabricated market observations."""

import importlib

import numpy as np
import pandas as pd
import pytest


def prices_fixture():
    return pd.DataFrame({'VTI': [100., 105., 84., 85.], 'IEF': [90., 91., 92., 93.]},
                        index=pd.date_range('2020-01-02', periods=4))


@pytest.mark.parametrize('problem', ['too_short', 'missing', 'unsorted', 'overflow'])
def test_eda_rejects_invalid_estimation_data(problem):
    eda = importlib.import_module('eda')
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
    eda = importlib.import_module('eda')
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
    eda = importlib.import_module('eda')
    output = tmp_path / 'invalid'
    with pytest.raises(ValueError):
        eda.save_eda(prices_fixture().iloc[:1], output)
    assert not output.exists()


def test_summarize_prices_has_estimation_only_statistics():
    eda = importlib.import_module('eda')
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
