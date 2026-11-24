"""Unit tests for optimizer.py.

All price data used here is SYNTHETIC and deterministic.  It is generated from
a fixed random seed purely to exercise the optimiser; it is not market data and
the resulting weights must not be reported as investment findings.
"""

import numpy as np
import pandas as pd
import pytest

import optimizer
import risk

TICKERS = ["VTI", "VXUS", "IEF", "SHY"]


def synthetic_prices(days=1000, seed=7):
    """Build a deterministic synthetic price matrix for four assets."""
    rng = np.random.default_rng(seed)
    daily_means = np.array([0.00045, 0.00030, 0.00012, 0.00004])
    daily_vols = np.array([0.0110, 0.0100, 0.0040, 0.0010])
    correlations = np.array(
        [
            [1.00, 0.85, 0.10, -0.05],
            [0.85, 1.00, 0.10, -0.05],
            [0.10, 0.10, 1.00, 0.80],
            [-0.05, -0.05, 0.80, 1.00],
        ]
    )
    covariance = np.outer(daily_vols, daily_vols) * correlations
    # Explicit contraction avoids spurious matmul warnings in the macOS fixture.
    shocks = np.einsum("ij,kj->ik", rng.standard_normal((days, len(TICKERS))),
                       np.linalg.cholesky(covariance))
    # Centre each column so the realised sample means equal ``daily_means``
    # exactly; this keeps the fixture deterministic and free of sampling noise.
    shocks -= shocks.mean(axis=0)
    returns = daily_means + shocks
    prices = 100.0 * np.cumprod(1.0 + returns, axis=0)
    index = pd.bdate_range("2015-01-02", periods=days)
    return pd.DataFrame(prices, index=index, columns=TICKERS)


PRICES = synthetic_prices()
BALANCED = risk.score_risk({question["id"]: "d" if i % 2 else "b" for i, question in enumerate(risk.QUESTIONNAIRE)})


def annualised_moments(prices):
    """Reproduce the optimiser's moment estimates for cross-checking."""
    values = prices.to_numpy(dtype=float)
    returns = values[1:] / values[:-1] - 1.0
    frame = pd.DataFrame(returns, index=prices.index[1:], columns=prices.columns)
    frame = frame.replace([np.inf, -np.inf], np.nan).dropna()
    periods = optimizer._infer_periods_per_year(frame.index)
    sample_means = frame.mean().to_numpy() * periods
    grand_mean = float(np.mean(sample_means))
    shrunk = (1.0 - optimizer.MEAN_SHRINKAGE) * sample_means + optimizer.MEAN_SHRINKAGE * grand_mean
    covariance = frame.cov().to_numpy() * periods
    return shrunk, covariance, periods, frame


@pytest.mark.parametrize("band", [item["band"] for item in risk.BANDS])
def test_weights_satisfy_contract_for_every_band(band):
    result = optimizer.optimize_portfolio(PRICES, {"band": band})
    weights = result["weights"]

    assert isinstance(weights, pd.Series)
    assert list(weights.index) == TICKERS
    assert np.isfinite(weights.to_numpy()).all()
    assert (weights >= 0.0).all()
    assert (weights <= 0.40 + 1e-8).all()
    assert weights.sum() == pytest.approx(1.0, abs=1e-10)

    assert isinstance(result["expected_return_annual"], float)
    assert isinstance(result["volatility_annual"], float)
    assert np.isfinite(result["expected_return_annual"])
    assert result["volatility_annual"] >= 0.0


def test_conservative_profile_has_lower_volatility_than_aggressive():
    conservative = optimizer.optimize_portfolio(PRICES, {"band": "conservative"})
    aggressive = optimizer.optimize_portfolio(PRICES, {"band": "aggressive"})

    assert conservative["volatility_annual"] < aggressive["volatility_annual"]


def test_reported_moments_match_weights():
    result = optimizer.optimize_portfolio(PRICES, {"band": "balanced"})
    weights = result["weights"].to_numpy()
    shrunk_means, covariance, _, _ = annualised_moments(PRICES)

    expected_return = float(weights @ shrunk_means)
    expected_volatility = float(np.sqrt(weights @ covariance @ weights))

    assert result["expected_return_annual"] == pytest.approx(expected_return, rel=1e-12)
    assert result["volatility_annual"] == pytest.approx(expected_volatility, rel=1e-12)


def test_metadata_describes_estimation_window_and_method():
    result = optimizer.optimize_portfolio(PRICES, {"band": "balanced"})
    metadata = result["metadata"]

    assert metadata["estimation_start"] == str(PRICES.index[1].date())
    assert metadata["estimation_end"] == str(PRICES.index[-1].date())
    assert metadata["n_observations"] == len(PRICES) - 1
    assert metadata["periods_per_year"] == 252
    assert metadata["return_type"] == "simple"
    assert metadata["constraints"]["long_only"] is True
    assert metadata["constraints"]["fully_invested"] is True
    assert metadata["constraints"]["max_weight"] == pytest.approx(0.40)
    assert metadata["risk_band"] == "balanced"
    assert metadata["mean_shrinkage"] == pytest.approx(optimizer.MEAN_SHRINKAGE)
    assert metadata["tickers"] == TICKERS
    assert metadata["solver"]["success"] is True


def test_same_input_gives_same_output():
    first = optimizer.optimize_portfolio(PRICES, {"band": "balanced"})
    second = optimizer.optimize_portfolio(PRICES, {"band": "balanced"})
    pd.testing.assert_series_equal(first["weights"], second["weights"])


def test_band_only_profile_matches_full_profile():
    by_band = optimizer.optimize_portfolio(PRICES, {"band": "growth"})
    full = optimizer.optimize_portfolio(PRICES, risk.score_risk(
        {question["id"]: "c" for question in risk.QUESTIONNAIRE}
    ))
    # "c" everywhere is 24 points, i.e. the growth band.
    assert full["metadata"]["risk_band"] == "growth"
    pd.testing.assert_series_equal(by_band["weights"], full["weights"])


def test_too_few_observations_raises():
    short = synthetic_prices(days=41)
    with pytest.raises(ValueError, match="not enough return observations"):
        optimizer.optimize_portfolio(short, {"band": "balanced"})


def test_infeasible_max_weight_raises():
    with pytest.raises(ValueError, match="infeasible constraints"):
        optimizer.optimize_portfolio(
            PRICES, {"risk_aversion": 3.5, "max_weight": 0.20}
        )


def test_missing_policy_raises():
    with pytest.raises(ValueError, match="must contain 'risk_aversion'"):
        optimizer.optimize_portfolio(PRICES, {})


def test_partial_profile_keeps_supplied_lambda():
    result = optimizer.optimize_portfolio(
        PRICES, {"band": "balanced", "risk_aversion": 1.0}
    )
    assert result["metadata"]["risk_aversion"] == 1.0
    assert result["metadata"]["constraints"]["max_weight"] == pytest.approx(0.40)


def test_unknown_band_raises():
    with pytest.raises(ValueError, match="unknown risk band"):
        optimizer.optimize_portfolio(PRICES, {"band": "very_safe"})


def test_non_positive_risk_aversion_raises():
    with pytest.raises(ValueError, match="'risk_aversion' must be a positive"):
        optimizer.optimize_portfolio(PRICES, {"risk_aversion": 0, "max_weight": 0.4})


def test_prices_must_be_dataframe():
    with pytest.raises(TypeError, match="must be a pandas DataFrame"):
        optimizer.optimize_portfolio(PRICES.to_numpy(), {"band": "balanced"})


def test_single_asset_raises():
    with pytest.raises(ValueError, match="at least two assets"):
        optimizer.optimize_portfolio(PRICES[["VTI"]], {"band": "balanced"})


def test_nan_prices_raise():
    prices = PRICES.copy()
    prices.iloc[10, 0] = np.nan
    with pytest.raises(ValueError, match="finite, strictly positive and not missing"):
        optimizer.optimize_portfolio(prices, {"band": "balanced"})


def test_non_positive_prices_raise():
    prices = PRICES.copy()
    prices.iloc[10, 0] = 0.0
    with pytest.raises(ValueError, match="finite, strictly positive and not missing"):
        optimizer.optimize_portfolio(prices, {"band": "balanced"})


def test_duplicate_dates_raise():
    prices = pd.concat([PRICES, PRICES.iloc[[-1]]])
    with pytest.raises(ValueError, match="sorted and unique"):
        optimizer.optimize_portfolio(prices, {"band": "balanced"})


def test_unsorted_dates_raise():
    prices = PRICES.iloc[::-1]
    with pytest.raises(ValueError, match="sorted and unique"):
        optimizer.optimize_portfolio(prices, {"band": "balanced"})


def test_non_datetime_index_raises():
    prices = PRICES.reset_index(drop=True)
    with pytest.raises(ValueError, match="DatetimeIndex"):
        optimizer.optimize_portfolio(prices, {"band": "balanced"})


def test_duplicate_tickers_are_rejected():
    prices = PRICES.set_axis(["VTI", "VTI", "IEF", "SHY"], axis=1)
    with pytest.raises(ValueError, match="ticker tokens must be unique"):
        optimizer.optimize_portfolio(prices, {"band": "balanced"})


def test_intraday_prices_are_rejected():
    prices = PRICES.set_axis(pd.date_range("2020-01-01", periods=len(PRICES), freq="h"))
    with pytest.raises(ValueError, match="daily midnight"):
        optimizer.optimize_portfolio(prices, {"band": "balanced"})


def test_monthly_annualization_is_independent_of_timestamp_resolution():
    dates = pd.date_range("2010-01-01", periods=100, freq="MS")
    prices = PRICES.iloc[:len(dates)].set_axis(dates.as_unit("us"))
    result = optimizer.optimize_portfolio(prices, {"band": "balanced"})
    assert result["metadata"]["periods_per_year"] == 12
    reference = optimizer.optimize_portfolio(prices.set_axis(dates.as_unit("ns")), {"band": "balanced"})
    assert result["volatility_annual"] == pytest.approx(reference["volatility_annual"])
    assert result["expected_return_annual"] == pytest.approx(reference["expected_return_annual"])


def test_nonfinite_returns_are_rejected_without_dropping_rows():
    prices = PRICES.copy()
    prices.iloc[20, 0] = 1e-308
    with pytest.raises(ValueError, match="returns must be finite"):
        optimizer.optimize_portfolio(prices, {"band": "balanced"})


def test_solver_failure_raises_instead_of_returning_equal_weights(monkeypatch):
    class FailedResult:
        success = False
        message = "forced solver failure"
        x = np.full(len(TICKERS), 0.25)
        nit = 1

    monkeypatch.setattr(optimizer, "minimize", lambda *args, **kwargs: FailedResult())

    with pytest.raises(optimizer.OptimizationError, match="forced solver failure"):
        optimizer.optimize_portfolio(PRICES, {"band": "balanced"})
