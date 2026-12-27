"""The five methods we publish every evening."""

METHODS = {
    "last_week": "Same day last week",
    "latest": "Latest official figure",
    "lightgbm": "LightGBM",
    "timesfm": "TimesFM 2.5",
    "average": "Average of LightGBM and TimesFM",
}
BENCHMARKS = ("last_week", "latest")
CONTENDERS = ("lightgbm", "timesfm", "average")
