"""Paired uncertainty estimates for dependent forecast losses (exploratory)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import t as student_t

from src.research import validate_panel

GROUPS = ["target", "information_mode", "data_kind", "window", "horizon"]


def block_indices(n, lead, rng, repetitions=1000):
    block = min(n, max(lead, int(np.ceil(n ** (1 / 3)))))
    starts = rng.integers(0, n, size=(repetitions, int(np.ceil(n / block))))
    indices = (starts[:, :, None] + np.arange(block)) % n
    return indices.reshape(repetitions, -1)[:, :n], block


def diebold_mariano(loss_difference, lead):
    """Bartlett Newey-West HAC + Harvey-Leybourne-Newbold correction.

    Positive statistic: model A's loss exceeds B's. Suppress small-sample p-values.
    Nested estimation, nonstationary losses and tuning limit any interpretation.
    """
    d = np.asarray(loss_difference, dtype=float)
    n = len(d)
    if not np.isfinite(d).all():
        raise ValueError("DM needs finite paired losses")
    if n < max(30, 5 * lead):
        return {
            "dm_stat": None,
            "dm_pvalue": None,
            "dm_lags": None,
            "dm_status": "insufficient_sample",
        }
    lag = min(n - 2, max(lead - 1, int(np.floor(4 * (n / 100) ** (2 / 9)))))
    centered = d - d.mean()
    variance = float(centered @ centered / n)
    for k in range(1, lag + 1):
        variance += 2 * (1 - k / (lag + 1)) * float(centered[k:] @ centered[:-k] / n)
    if variance <= np.finfo(float).eps:
        return {
            "dm_stat": None,
            "dm_pvalue": None,
            "dm_lags": lag,
            "dm_status": "degenerate_variance",
        }
    correction = np.sqrt((n + 1 - 2 * lead + lead * (lead - 1) / n) / n)
    statistic = float(d.mean() / np.sqrt(variance / n) * correction)
    return {
        "dm_stat": statistic,
        "dm_pvalue": float(2 * student_t.sf(abs(statistic), df=n - 1)),
        "dm_lags": lag,
        "dm_status": "exploratory_hac_hln",
    }


def summarize(predictions: pd.DataFrame, *, seed=42, repetitions=1000):
    validate_panel(predictions)
    rng = np.random.default_rng(seed)
    rows = []
    for key, group in predictions.groupby(GROUPS + ["model"], sort=True):
        group = group.sort_values("origin")
        error = (group.forecast - group.actual).to_numpy()
        indices, block = block_indices(
            len(error), int(group.lead_from_last_observation.max()), rng, repetitions
        )
        mae_ci = np.quantile(np.mean(np.abs(error[indices]), axis=1), [0.025, 0.975])
        rmse_ci = np.quantile(
            np.sqrt(np.mean(error[indices] ** 2, axis=1)), [0.025, 0.975]
        )
        intervals = group.lower.notna() & group.upper.notna()
        coverage = (group.loc[intervals, "actual"] >= group.loc[intervals, "lower"]) & (
            group.loc[intervals, "actual"] <= group.loc[intervals, "upper"]
        )
        rows.append(
            {
                **dict(zip(GROUPS + ["model"], key)),
                "n": len(error),
                "mae": float(np.mean(abs(error))),
                "rmse": float(np.sqrt(np.mean(error**2))),
                "mae_low": mae_ci[0],
                "mae_high": mae_ci[1],
                "rmse_low": rmse_ci[0],
                "rmse_high": rmse_ci[1],
                "bootstrap_block": block,
                "coverage": float(coverage.mean()) if intervals.any() else None,
                "interval_n": int(intervals.sum()),
                "mean_interval_width": float(
                    (
                        group.loc[intervals, "upper"] - group.loc[intervals, "lower"]
                    ).mean()
                )
                if intervals.any()
                else None,
            }
        )
    return pd.DataFrame(rows)


def paired_comparisons(predictions: pd.DataFrame, seed=42, repetitions=1000):
    validate_panel(predictions)
    rng = np.random.default_rng(seed)
    rows = []
    for key, group in predictions.groupby(GROUPS, sort=True):
        errors = (
            group.assign(error=group.forecast - group.actual)
            .pivot(index="origin", columns="model", values="error")
            .sort_index()
        )
        lead = int(group.lead_from_last_observation.max())
        indices, block = block_indices(len(errors), lead, rng, repetitions)
        # Hypothesis-driven ML comparisons, including linear Ridge as comparator.
        for model in ("hgb", "ridge"):
            for baseline in ("naive", "seasonal_naive", "sarima"):
                if model not in errors or baseline not in errors:
                    continue
                a, b = errors[model].to_numpy(), errors[baseline].to_numpy()
                delta_mae = abs(a) - abs(b)
                delta_mse = a**2 - b**2
                ci = np.quantile(delta_mae[indices].mean(axis=1), [0.025, 0.975])
                rmse_ci = np.quantile(
                    np.sqrt((a[indices] ** 2).mean(axis=1))
                    - np.sqrt((b[indices] ** 2).mean(axis=1)),
                    [0.025, 0.975],
                )
                rows.append(
                    {
                        **dict(zip(GROUPS, key)),
                        "model": model,
                        "baseline": baseline,
                        "n": len(a),
                        "delta_mae": delta_mae.mean(),
                        "delta_mae_low": ci[0],
                        "delta_mae_high": ci[1],
                        "delta_rmse": np.sqrt(np.mean(a**2)) - np.sqrt(np.mean(b**2)),
                        "delta_rmse_low": rmse_ci[0],
                        "delta_rmse_high": rmse_ci[1],
                        "bootstrap_block": block,
                        **diebold_mariano(delta_mse, lead),
                    }
                )
    result = pd.DataFrame(rows)
    if result.empty:
        return result
    result["dm_pvalue_holm"] = np.nan
    valid = result.dm_pvalue.dropna().sort_values()
    if len(valid):
        adjusted = np.minimum(
            1, np.maximum.accumulate(valid.to_numpy() * np.arange(len(valid), 0, -1))
        )
        result.loc[valid.index, "dm_pvalue_holm"] = adjusted
    return result


def heterogeneity(predictions: pd.DataFrame):
    validate_panel(predictions)
    frame = predictions.copy()
    # Periods and descriptive threshold fixed in source, not selected for wins.
    year = pd.to_datetime(frame.date).dt.year
    frame["period"] = np.select(
        [year <= 2019, year <= 2022],
        ["through_2019", "2020_2022"],
        default="2023_onward",
    )
    rows = []
    for dimension in ("period", "regime"):
        for key, group in frame.groupby(GROUPS + ["model", dimension], sort=True):
            e = group.forecast - group.actual
            rows.append(
                {
                    **dict(zip(GROUPS + ["model", "segment"], key)),
                    "dimension": dimension,
                    "n": len(e),
                    "mae": abs(e).mean(),
                    "rmse": np.sqrt(np.mean(e**2)),
                }
            )
    return pd.DataFrame(rows)
