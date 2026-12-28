"""LightGBM: how far will tomorrow land from what the calendar alone suggests?

It learns the log ratio between the real peak and the "expected" one (recent level x weekday x
festival). Demand keeps growing and tree models cannot predict a level they have never seen, so
they are only asked for the difference. One model covers all five states.
"""

from __future__ import annotations

import os
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from peakcast import features

ROUNDS = 400
SEEDS = (1, 2, 3)  # the average of three models is steadier than any one of them
HALF_LIFE_DAYS = 365  # a day one year old counts half as much as yesterday
PARAMS: dict[str, Any] = {
    "learning_rate": 0.03,
    "num_leaves": 15,
    "min_data_in_leaf": 25,
    "feature_fraction": 0.5,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 5.0,
    "max_bin": 127,
    "verbosity": -1,
    "deterministic": True,
    "force_row_wise": True,
}
OBJECTIVES: dict[str, dict[str, Any]] = {
    "mid": {"objective": "l1"},
    "low": {"objective": "quantile", "alpha": 0.1},
    "high": {"objective": "quantile", "alpha": 0.9},
}


def _matrix(rows: pd.DataFrame) -> pd.DataFrame:
    return rows[["state", *features.inputs(rows)]]


def fit(
    rows: pd.DataFrame,
    actual: pd.Series,
    threads: int | None = None,
    seeds: tuple[int, ...] = SEEDS,
) -> dict[str, list[lgb.Booster]]:
    """Train on past evenings whose outcome is already official."""
    log_ratio = np.log(actual.to_numpy(dtype=float) / rows["expected"].to_numpy(dtype=float))
    age = (rows["target"].max() - rows["target"]).dt.days.to_numpy()
    data = lgb.Dataset(
        _matrix(rows),
        log_ratio,
        weight=0.5 ** (age / HALF_LIFE_DAYS),
        categorical_feature=["state"],
        free_raw_data=False,
        params={"max_bin": PARAMS["max_bin"], "verbosity": -1},
    )
    threads = threads or min(4, os.cpu_count() or 1)
    models: dict[str, list[lgb.Booster]] = {}
    for part, objective in OBJECTIVES.items():
        models[part] = [
            lgb.train({**PARAMS, **objective, "seed": s, "num_threads": threads}, data, ROUNDS)
            for s in (seeds if part == "mid" else seeds[:1])
        ]
    return models


def predict(models: dict[str, list[lgb.Booster]], rows: pd.DataFrame) -> pd.DataFrame:
    """Forecast in MW, with a first guess at the range (calibrated later in ranges.py)."""
    matrix = _matrix(rows)
    part = {
        name: np.mean([np.asarray(m.predict(matrix)) for m in group], axis=0)
        for name, group in models.items()
    }
    expected = rows["expected"].to_numpy(dtype=float)
    mid = part["mid"]
    return pd.DataFrame(
        {
            "mw": expected * np.exp(mid),
            "low": expected * np.exp(np.minimum(part["low"], mid)),
            "high": expected * np.exp(np.maximum(part["high"], mid)),
        },
        index=rows.index,
    )
