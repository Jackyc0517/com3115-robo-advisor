"""Offline end-to-end test using synthetic prices."""
import json

import pandas as pd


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
