"""Deterministic forecasting candidates; no access to outer test observations."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.statespace.sarimax import SARIMAX
from threadpoolctl import threadpool_limits

GRIDS = {
    "naive": [{}],
    "seasonal_naive": [{}],
    "ridge": [{"alpha": a} for a in (0.1, 10.0, 100.0)],
    "hgb": [
        {"max_leaf_nodes": leaves, "l2_regularization": reg}
        for leaves, reg in ((3, 1.0), (7, 10.0))
    ],
    "sarima": [
        {"order": order, "seasonal_order": (1, 0, 0, 12)}
        for order in ((1, 0, 0), (0, 0, 1))
    ],
}
DEFAULT_MODELS = tuple(GRIDS)


def _features(values, target_month):
    return list(values[-12:][::-1]) + [
        np.sin(2 * np.pi * target_month / 12),
        np.cos(2 * np.pi * target_month / 12),
    ]


def predict_model(kind: str, history: pd.Series, lead: int, params: dict, alpha=0.1):
    """Return target-month mean, interval bounds and numerical warnings.

    SARIMA intervals are Gaussian conditional on parameters/model, not calibrated
    ML intervals. Recursive ML never consumes realized intermediate target values.
    """
    values = history.to_numpy(dtype=float)
    notices = []
    lower = upper = None
    if kind == "naive":
        mean = values[-1]
    elif kind == "seasonal_naive":
        mean = values[-12 + (lead - 1) % 12]
    elif kind in ("sarima", "sarimax"):
        extra = {}
        model_params = {k: v for k, v in params.items() if k != "exog"}
        if kind == "sarimax":
            # Explicit known/scenario exog, never fetch or infer future observations.
            exog = params["exog"]
            extra["exog"] = exog["train"]
        fitted = None
        for optimizer in ("lbfgs", "powell"):
            with (
                warnings.catch_warnings(record=True) as caught,
                threadpool_limits(limits=1),
            ):
                warnings.simplefilter("always")
                candidate = SARIMAX(
                    history,
                    trend="c",
                    enforce_stationarity=True,
                    enforce_invertibility=True,
                    **model_params,
                    **extra,
                ).fit(disp=False, maxiter=500, method=optimizer)
            notices.extend(f"{optimizer}: {w.message}" for w in caught)
            if candidate.mle_retvals.get("converged", False):
                fitted = candidate
                notices.append(f"converged optimizer={optimizer}")
                break
            notices.append(
                f"nonconverged optimizer={optimizer}; retry same specification"
            )
        if fitted is None:
            raise ValueError("SARIMA did not converge")
        forecast_args = {"exog": exog["future"]} if kind == "sarimax" else {}
        result = fitted.get_forecast(steps=lead, **forecast_args)
        mean = np.asarray(result.predicted_mean)[-1]
        lower, upper = np.asarray(result.conf_int(alpha=alpha))[-1]
    else:
        X, y = [], []
        for i in range(12, len(values)):
            X.append(_features(values[:i], history.index[i].month))
            y.append(values[i])
        if kind == "ridge":
            model = make_pipeline(StandardScaler(), Ridge(**params))
        elif kind == "hgb":
            model = HistGradientBoostingRegressor(
                **params,
                max_iter=60,
                min_samples_leaf=8,
                early_stopping=False,
                random_state=42,
            )
        else:
            raise ValueError(f"Unknown model: {kind}")
        with threadpool_limits(limits=1):
            model.fit(np.asarray(X), np.asarray(y))
            path = list(values)
            for step in range(1, lead + 1):
                month = (history.index[-1].to_period("M") + step).month
                path.append(
                    float(
                        model.predict(np.asarray([_features(np.asarray(path), month)]))[
                            0
                        ]
                    )
                )
        mean = path[-1]
    if not np.isfinite(mean) or (
        lower is not None and not np.isfinite([lower, upper]).all()
    ):
        raise ValueError("Invalid forecast/interval")
    if lower is not None and not lower <= mean <= upper:
        raise ValueError("Invalid interval ordering")
    return (
        float(mean),
        None if lower is None else float(lower),
        None if upper is None else float(upper),
        notices,
    )


def select_params(kind: str, folds: list, *, alpha=0.1):
    """Two/three rolling validation origins, wholly within outer training data.

    Every candidate uses exactly the same folds. A failed candidate is excluded
    explicitly; no fallback to another model is disguised as the requested one.
    """
    candidates = GRIDS[kind]
    if len(candidates) == 1:
        return candidates[0], []
    if len(folds) < 2:
        raise ValueError("Insufficient inner temporal folds")
    scores = []
    for params in candidates:
        errors, failures, fold_notices = [], [], []
        for history, lead, actual, origin, target in folds:
            try:
                mean, _, _, notices = predict_model(kind, history, lead, params, alpha)
                errors.append(abs(mean - actual))
                fold_notices.append({"origin": str(origin), "warnings": notices})
            except (ValueError, np.linalg.LinAlgError) as exc:
                failures.append(str(exc))
        scores.append(
            {
                "params": params,
                "mae": float(np.mean(errors)) if not failures else None,
                "failures": failures,
                "fold_notices": fold_notices,
                "n": len(errors),
            }
        )
    valid = [s for s in scores if s["mae"] is not None]
    if not valid:
        raise ValueError(f"All inner candidates failed: {scores}")
    best = min(valid, key=lambda s: s["mae"])
    return best["params"], scores
