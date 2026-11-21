"""Mean-variance portfolio optimisation for the COM3115 robo-advisor (Part B).

The optimiser receives *estimation-period* prices only.  Weights are chosen
without any knowledge of the validation or test periods, so the backtest that
runs afterwards is a genuine out-of-sample check rather than a tuned result.

Method
------
For a risk profile with risk aversion ``lambda`` and per-asset cap ``cap`` we
solve

    maximise    w' mu - (lambda / 2) * w' Sigma w
    subject to  sum(w) = 1,  0 <= w_i <= cap

where ``mu`` and ``Sigma`` are annualised estimates built from simple daily
returns.  This is the standard Markowitz mean-variance objective; ``lambda``
controls how strongly variance is penalised.

Two choices keep the result honest:

* The sample mean return is shrunk towards the cross-sectional average
  (``MEAN_SHRINKAGE``).  Historical means are noisy, so the optimiser is not
  allowed to bet everything on the asset with the highest past return.
* A per-asset cap prevents a single position from dominating the portfolio.

Failures are explicit: if the problem is infeasible or the solver does not
converge, an exception is raised.  Equal weights are never substituted.
"""

import numpy as np
import pandas as pd

try:
    from scipy.optimize import minimize
except ImportError as exc:  # pragma: no cover - depends on the environment
    raise ImportError(
        "optimizer.py requires scipy (scipy.optimize.minimize). "
        "Install it with 'pip install scipy' or add it to requirements.txt."
    ) from exc

from risk import BANDS

#: Minimum number of return observations required before estimating moments.
MIN_OBSERVATIONS = 60

#: Weight of the cross-sectional average in the shrunk mean-return estimate.
MEAN_SHRINKAGE = 0.5

#: Small ridge added to the covariance used by the solver for conditioning.
RIDGE_RELATIVE = 1e-8

#: Numerical tolerance used when checking the final weights.  The backtest
#: accepts a weight sum within 1e-10, so the optimiser must meet the same bound.
WEIGHT_TOL = 1e-10

#: Solver settings.
MAX_ITERATIONS = 1000
FUNCTION_TOLERANCE = 1e-12


class OptimizationError(RuntimeError):
    """Raised when a valid, fully invested long-only solution cannot be found."""


def _validate_prices(estimation_prices):
    """Check the estimation price matrix and return it unchanged.

    The contract matches ``data.validate_prices``: sorted, unique, timezone-naive
    daily dates; one numeric ticker column per asset; finite positive values.
    Bad input is rejected, never sorted, filled or repaired.
    """
    if not isinstance(estimation_prices, pd.DataFrame):
        raise TypeError(
            "estimation_prices must be a pandas DataFrame of prices, "
            f"got {type(estimation_prices).__name__}"
        )
    if estimation_prices.empty:
        raise ValueError("estimation_prices is empty")
    if estimation_prices.shape[1] < 2:
        raise ValueError(
            "estimation_prices must contain at least two assets, "
            f"got {estimation_prices.shape[1]}"
        )

    index = estimation_prices.index
    if not isinstance(index, pd.DatetimeIndex) or index.tz is not None:
        raise ValueError("estimation_prices must have a timezone-naive DatetimeIndex")
    if index.hasnans or not index.is_unique or not index.is_monotonic_increasing:
        raise ValueError("estimation_prices dates must be valid, sorted and unique")

    for dtype in estimation_prices.dtypes:
        if (not pd.api.types.is_numeric_dtype(dtype)
                or pd.api.types.is_bool_dtype(dtype)
                or pd.api.types.is_complex_dtype(dtype)):
            raise ValueError("estimation_prices must contain real numeric prices")

    values = estimation_prices.to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(values).all():
        raise ValueError("estimation_prices contains NaN or infinite values")
    if (values <= 0).any():
        raise ValueError("estimation_prices contains non-positive prices")

    return estimation_prices


def _simple_returns(prices):
    """Compute simple returns and drop rows containing NaN or infinity."""
    values = prices.to_numpy(dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        returns = values[1:] / values[:-1] - 1.0
    frame = pd.DataFrame(returns, index=prices.index[1:], columns=prices.columns)
    frame = frame.replace([np.inf, -np.inf], np.nan)
    return frame.dropna()


def _infer_periods_per_year(index):
    """Infer the number of observations per year from the date spacing."""
    gaps = np.diff(index.view("int64")) / (86400.0 * 1e9)
    median_gap = float(np.median(gaps))
    if median_gap <= 2.0:
        return 252
    if median_gap <= 10.0:
        return 52
    if median_gap <= 20.0:
        return 26
    if median_gap <= 45.0:
        return 12
    if median_gap <= 100.0:
        return 4
    return 1


def _resolve_profile(risk_profile):
    """Validate the risk profile and return (band, label, lambda, cap)."""
    if not isinstance(risk_profile, dict):
        raise TypeError(
            "risk_profile must be a dict, typically returned by risk.score_risk, "
            f"got {type(risk_profile).__name__}"
        )

    band = risk_profile.get("band")
    label = risk_profile.get("label")
    risk_aversion = risk_profile.get("risk_aversion")
    max_weight = risk_profile.get("max_weight")

    # Allow callers to pass only the band name; fill any missing policy field
    # from risk.BANDS.  Explicitly supplied values are kept as they are.
    if risk_aversion is None or max_weight is None:
        if band is None:
            raise ValueError(
                "risk_profile must contain 'risk_aversion' and 'max_weight', "
                "or a 'band' that appears in risk.BANDS"
            )
        match = next((item for item in BANDS if item["band"] == band), None)
        if match is None:
            known = ", ".join(item["band"] for item in BANDS)
            raise ValueError(f"unknown risk band '{band}'; expected one of: {known}")
        if risk_aversion is None:
            risk_aversion = match["risk_aversion"]
        if max_weight is None:
            max_weight = match["max_weight"]
        label = label or match["label"]

    try:
        risk_aversion = float(risk_aversion)
        max_weight = float(max_weight)
    except (TypeError, ValueError) as exc:
        raise ValueError("'risk_aversion' and 'max_weight' must be numbers") from exc

    if not np.isfinite(risk_aversion) or risk_aversion <= 0:
        raise ValueError(
            f"'risk_aversion' must be a positive finite number, got {risk_aversion}"
        )
    if not np.isfinite(max_weight) or not 0.0 < max_weight <= 1.0:
        raise ValueError(
            f"'max_weight' must be in (0, 1], got {max_weight}"
        )

    return band, label, risk_aversion, max_weight


def _fix_weight_sum(weights, max_weight):
    """Move the numerical residual to the asset with the most room."""
    residual = 1.0 - weights.sum()
    if residual != 0.0:
        if residual > 0:
            index = int(np.argmax(max_weight - weights))
        else:
            index = int(np.argmax(weights))
        weights[index] += residual
    return weights


def _solve_weights(mu, covariance, risk_aversion, max_weight):
    """Maximise the mean-variance objective under the long-only constraints."""
    n_assets = mu.shape[0]

    if max_weight * n_assets < 1.0 - 1e-12:
        raise ValueError(
            f"infeasible constraints: max_weight={max_weight} allows at most "
            f"{max_weight * n_assets:.2f} of the portfolio for {n_assets} assets"
        )

    def negative_utility(weights):
        return -(mu @ weights - 0.5 * risk_aversion * (weights @ covariance @ weights))

    def negative_utility_gradient(weights):
        return -(mu - risk_aversion * (covariance @ weights))

    bounds = [(0.0, max_weight)] * n_assets
    constraints = ({"type": "eq", "fun": lambda w: np.sum(w) - 1.0},)
    start = np.full(n_assets, 1.0 / n_assets)

    result = minimize(
        negative_utility,
        start,
        jac=negative_utility_gradient,
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"maxiter": MAX_ITERATIONS, "ftol": FUNCTION_TOLERANCE},
    )

    if not result.success:
        raise OptimizationError(
            "mean-variance optimisation failed: " + str(result.message)
        )

    weights = np.clip(np.asarray(result.x, dtype=float), 0.0, max_weight)
    weights = _fix_weight_sum(weights, max_weight)
    # Snap numerical dust (e.g. 1e-17) to zero so reported weights stay clean.
    weights = np.where(weights < 1e-12, 0.0, weights)
    weights = _fix_weight_sum(weights, max_weight)

    if not np.isfinite(weights).all():
        raise OptimizationError("optimisation produced non-finite weights")
    if (weights < -WEIGHT_TOL).any() or (weights > max_weight + WEIGHT_TOL).any():
        raise OptimizationError("optimisation produced weights outside the allowed bounds")
    if abs(weights.sum() - 1.0) > WEIGHT_TOL:
        raise OptimizationError("optimisation produced weights that do not sum to one")

    return weights, result


def optimize_portfolio(estimation_prices, risk_profile):
    """Calculate MPT weights using estimation-period prices only.

    Parameters
    ----------
    estimation_prices : pandas.DataFrame
        Price levels indexed by date, one column per asset.  Only the rows
        supplied here are used; no later data is read.
    risk_profile : dict
        Either the output of ``risk.score_risk`` or any dict containing
        ``risk_aversion`` and ``max_weight`` (or a ``band`` from ``risk.BANDS``).

    Returns
    -------
    dict
        ``weights`` (pandas.Series indexed by ticker), ``expected_return_annual``
        and ``volatility_annual`` (decimal fractions), and ``metadata``
        describing the estimation window, method, constraints and assumptions.

    Raises
    ------
    TypeError, ValueError, OptimizationError
        For invalid inputs, infeasible constraints or solver failure.
    """
    prices = _validate_prices(estimation_prices)
    band, label, risk_aversion, max_weight = _resolve_profile(risk_profile)

    returns = _simple_returns(prices)
    if len(returns) < MIN_OBSERVATIONS:
        raise ValueError(
            f"not enough return observations: got {len(returns)}, "
            f"need at least {MIN_OBSERVATIONS}"
        )

    periods_per_year = _infer_periods_per_year(returns.index)
    sample_means = returns.mean().to_numpy() * periods_per_year
    covariance = returns.cov().to_numpy() * periods_per_year

    if not np.isfinite(sample_means).all() or not np.isfinite(covariance).all():
        raise ValueError("return moments contain NaN or infinite values")

    # Shrink historical means towards their cross-sectional average so that the
    # optimiser does not treat noisy past averages as reliable forecasts.
    grand_mean = float(np.mean(sample_means))
    shrunk_means = (1.0 - MEAN_SHRINKAGE) * sample_means + MEAN_SHRINKAGE * grand_mean

    # A tiny ridge keeps the solver well conditioned; it is negligible relative
    # to the scale of the covariance matrix.
    ridge = RIDGE_RELATIVE * float(np.trace(covariance)) / prices.shape[1]
    solver_covariance = covariance + ridge * np.eye(prices.shape[1])

    weights, result = _solve_weights(
        shrunk_means, solver_covariance, risk_aversion, max_weight
    )

    expected_return = float(weights @ shrunk_means)
    variance = float(weights @ covariance @ weights)
    volatility = float(np.sqrt(max(variance, 0.0)))

    weight_series = pd.Series(weights, index=prices.columns, name="weight")

    metadata = {
        "estimation_start": str(returns.index[0].date()),
        "estimation_end": str(returns.index[-1].date()),
        "n_observations": int(len(returns)),
        "n_price_rows": int(len(prices)),
        "periods_per_year": int(periods_per_year),
        "return_type": "simple",
        "method": "Markowitz mean-variance utility maximisation",
        "objective": "maximise w'mu - (lambda/2) * w'Sigma w",
        "constraints": {
            "long_only": True,
            "fully_invested": True,
            "sum_to_one": True,
            "max_weight": max_weight,
        },
        "risk_band": band,
        "risk_label": label,
        "risk_aversion": risk_aversion,
        "mean_shrinkage": MEAN_SHRINKAGE,
        "mean_shrinkage_target": "cross-sectional average of annualised sample means",
        "expected_return_basis": (
            "shrunk historical means; a model input, not a forecast of future returns"
        ),
        "risk_free_rate": None,
        "risk_free_rate_note": (
            "not used for weight selection; the backtest owns any Sharpe calculation"
        ),
        "solver": {
            "name": "SLSQP",
            "success": bool(result.success),
            "iterations": int(result.nit),
            "message": str(result.message),
        },
        "assumptions": [
            "annualisation uses the inferred sampling frequency of the price index",
            "transaction costs are handled by the backtest, not by the optimiser",
            "expected returns are shrunk historical means and are not forecasts",
        ],
        "tickers": [str(ticker) for ticker in prices.columns],
    }

    return {
        "weights": weight_series,
        "expected_return_annual": expected_return,
        "volatility_annual": volatility,
        "metadata": metadata,
    }
