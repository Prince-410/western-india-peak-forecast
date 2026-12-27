"""TimesFM 2.5, Google's open forecasting model, used as it comes: no training on our data.

It sees only past daily peaks. The newest official figure is for yesterday, so tomorrow is the
second step ahead. Version 3.0 exists, but its weights are not licensed for general use; the 2.5
weights are Apache-2.0.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from peakcast import clock, db, features, festivals

CHECKPOINT = "google/timesfm-2.5-200m-pytorch"
REVISION = "1d952420fba87f3c6dee4f240de0f1a0fbc790e3"
CONTEXT = 1024  # days of history shown to the model
BATCH = 40


def load() -> Any:
    import timesfm  # heavy, and only installed where it is needed
    import torch

    torch.manual_seed(0)
    model = timesfm.TimesFM_2p5_200M_torch.from_pretrained(
        CHECKPOINT, revision=REVISION, torch_compile=False
    )
    model.compile(
        timesfm.ForecastConfig(
            max_context=CONTEXT,
            max_horizon=128,
            normalize_inputs=True,
            per_core_batch_size=BATCH,
            use_continuous_quantile_head=True,
            force_flip_invariance=True,
            infer_is_positive=True,
            fix_quantile_crossing=True,
        )
    )
    return model


def histories(
    connection: Any, evenings: Sequence[date], calendar: bool
) -> tuple[list[tuple[pd.Timestamp, str]], list[np.ndarray], list[int], list[float]]:
    """For each evening and state: past peaks as known then, and how many steps ahead tomorrow is.

    With `calendar`, known festival drops are first taken out of the history, and tomorrow's
    festival effect (measured in earlier years) is put back on the forecast.
    """
    last = max(evenings)
    versions = db.peak_versions(connection, clock.cutoff(last))
    days = pd.date_range(festivals.FIRST_DAY, pd.Timestamp(last) + pd.Timedelta(days=1))
    if calendar:
        newest = versions.drop_duplicates(["date", "state"], keep="last")
        peaks = newest.pivot(index="date", columns="state", values="peak_mw").reindex(days)
        factor = np.exp(festivals.expected(peaks, db.holidays(connection), days))
    else:
        factor = pd.DataFrame(1.0, index=days, columns=features.STATES)
    keys, series, steps, undo = [], [], [], []
    for evening in evenings:
        seen = versions[versions["known_at"] <= clock.stamp(clock.cutoff(evening))]
        seen = seen.drop_duplicates(["date", "state"], keep="last")
        target = pd.Timestamp(evening) + pd.Timedelta(days=1)
        for state, past in seen.groupby("state"):
            values = past.set_index("date")["peak_mw"].sort_index().asfreq("D")
            values = values / factor[str(state)].reindex(values.index)
            keys.append((target, str(state)))
            series.append(values.to_numpy(dtype=float)[-CONTEXT:])
            steps.append((target - values.index[-1]).days)
            undo.append(float(factor.at[target, str(state)]))
    return keys, series, steps, undo


def predict(
    connection: Any, evenings: Sequence[date], model: Any = None, calendar: bool = False
) -> pd.DataFrame:
    model = model or load()
    keys, series, steps, undo = histories(connection, evenings, calendar)
    furthest = max(steps)
    points, quantiles = [], []
    for i in range(0, len(series), BATCH):
        middle, spread = model.forecast(horizon=furthest, inputs=series[i : i + BATCH])
        points.append(middle)
        quantiles.append(spread)
    middle, spread = np.concatenate(points), np.concatenate(quantiles)
    pick = np.arange(len(keys)), np.array(steps) - 1
    # `spread` holds the mean and then the 10%, 20% ... 90% points
    out = pd.DataFrame(
        {"mw": middle[pick], "low": spread[..., 1][pick], "high": spread[..., 9][pick]},
        index=pd.MultiIndex.from_tuples(keys, names=["day", "place"]),
    ).mul(undo, axis=0)
    order = {s: i for i, s in enumerate(features.STATES)}
    return out.sort_index(key=lambda level: level.map(order) if level.name == "place" else level)
