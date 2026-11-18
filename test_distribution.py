"""Return distribution export check with synthetic data."""
import pandas as pd
from eda import save_eda


def test_eda_exports_return_distribution(tmp_path):
    prices = pd.DataFrame({'VTI': [100., 102., 101., 103.]},
                          index=pd.date_range('2022-01-03', periods=4, freq='B'))
    paths = save_eda(prices, tmp_path)
    assert paths['return_distribution_chart'].is_file()
    assert paths['return_distribution_chart'].stat().st_size > 0
