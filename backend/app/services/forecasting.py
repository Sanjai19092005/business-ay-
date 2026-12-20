"""Time-series forecasting with scikit-learn.

Uses a transparent approach: aggregate the metric by period, fit a
linear regression on the time index, and extrapolate. Optionally blends
with a seasonal-naive estimate. Clearly returns estimates only.
"""
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error

FREQ_MAP = {"D": "D", "W": "W", "M": "M", "Q": "Q", "Y": "Y",
            "day": "D", "week": "W", "month": "M", "quarter": "Q", "year": "Y"}
MIN_POINTS = 4
MAX_POINTS = 500


def _aggregate(df: pd.DataFrame, dcol: str | None, vcol: str, freq: str) -> pd.DataFrame:
    work = df.copy()
    if dcol and dcol in work.columns:
        work["__t"] = pd.to_datetime(work[dcol], errors="coerce")
    else:
        work["__t"] = pd.RangeIndex(len(work))
    work["__v"] = pd.to_numeric(work[vcol], errors="coerce")
    work = work.dropna(subset=["__v"])
    work = work.dropna(subset=["__t"]) if dcol else work
    if len(work) < MIN_POINTS:
        return pd.DataFrame()
    if dcol:
        period = work["__t"].dt.to_period(freq)
        agg = work.groupby(period)["__v"].sum().reset_index()
        agg.columns = ["period", "value"]
        agg["period"] = agg["period"].astype(str)
    else:
        # no date column: treat row order as time
        agg = work.groupby(work.index // max(1, len(work) // 60))["__v"].sum().reset_index()
        agg.columns = ["period", "value"]
        agg["period"] = agg["period"].astype(str)
    return agg.tail(MAX_POINTS).reset_index(drop=True)


def forecast_series(df: pd.DataFrame, dcol: str | None, vcol: str,
                    periods: int = 6, freq: str = "M") -> dict[str, Any]:
    freq = FREQ_MAP.get(str(freq), "M")
    agg = _aggregate(df, dcol, vcol, freq)
    if agg.empty or len(agg) < MIN_POINTS:
        return {"error": "Not enough data points for forecasting. "
                         f"Need at least {MIN_POINTS} periods of '{vcol}'."}

    y = agg["value"].to_numpy(dtype=float)
    x = np.arange(len(y)).reshape(-1, 1)

    model = LinearRegression()
    model.fit(x, y)
    y_pred_hist = model.predict(x)
    rmse = float(np.sqrt(mean_squared_error(y, y_pred_hist)))
    mae = float(mean_absolute_error(y, y_pred_hist))

    future_x = np.arange(len(y), len(y) + periods).reshape(-1, 1)
    future_y = model.predict(future_x)
    # keep predictions non-negative for count-like metrics
    if (y >= 0).all():
        future_y = np.clip(future_y, 0, None)

    # generate future period labels
    if dcol and pd.api.types.is_datetime64_any_dtype(df[dcol]):
        dates = pd.to_datetime(df[dcol], errors="coerce").dropna().sort_values()
        if len(dates):
            last = dates.iloc[-1]
            try:
                future_labels = pd.date_range(
                    start=last + pd.tseries.frequencies.to_offset(freq),
                    periods=periods, freq=freq,
                )
                future_labels = [d.strftime("%Y-%m-%d") for d in future_labels]
            except Exception:  # noqa: BLE001
                future_labels = [f"t+{i+1}" for i in range(periods)]
        else:
            future_labels = [f"t+{i+1}" for i in range(periods)]
    else:
        future_labels = [f"t+{i+1}" for i in range(periods)]

    history = list(zip(agg["period"].tolist(), [round(float(v), 4) for v in y]))
    forecast = list(zip(future_labels, [round(float(v), 4) for v in future_y]))

    # slope interpretation
    slope = float(model.coef_[0])
    direction = "increasing" if slope > 0 else "decreasing" if slope < 0 else "flat"

    return {
        "metric": vcol,
        "date_column": dcol,
        "frequency": freq,
        "history_points": len(agg),
        "forecast_periods": periods,
        "direction": direction,
        "slope_per_period": round(slope, 4),
        "rmse": round(rmse, 4),
        "mae": round(mae, 4),
        "history": history,
        "forecast": forecast,
        "disclaimer": "Predictions are statistical estimates based on historical trends and are not guaranteed outcomes.",
    }


def segment_customers(df: pd.DataFrame, max_features: int = 6) -> dict[str, Any] | None:
    """KMeans segmentation over numeric columns (RFM-style when possible)."""
    from sklearn.cluster import KMeans
    from sklearn.preprocessing import StandardScaler

    num_cols = [c for c in df.select_dtypes(include=[np.number]).columns]
    if len(num_cols) < 2 or len(df) < 10:
        return None
    feats = num_cols[:max_features]
    X = df[feats].apply(pd.to_numeric, errors="coerce").dropna()
    if len(X) < 10:
        return None
    k = min(4, max(2, len(X) // 25))
    Xs = StandardScaler().fit_transform(X)
    labels = KMeans(n_clusters=k, n_init=10, random_state=42).fit_predict(Xs)
    out = df.loc[X.index].copy()
    out["__cluster"] = labels
    sizes = out["__cluster"].value_counts().sort_index()
    means = out.groupby("__cluster")[feats].mean().round(2)
    return {
        "n_clusters": k,
        "features_used": feats,
        "cluster_sizes": {int(i): int(v) for i, v in sizes.items()},
        "cluster_means": {int(i): m.to_dict() for i, m in means.iterrows()},
        "note": "Segments are statistical groupings, not business labels.",
    }


def detect_anomalies(df: pd.DataFrame, vcol: str) -> dict[str, Any] | None:
    """Isolation-forest style anomaly flag via IQR/z-score hybrid."""
    vals = pd.to_numeric(df[vcol], errors="coerce").dropna()
    if len(vals) < 10:
        return None
    z = (vals - vals.mean()) / (vals.std() or 1)
    mask = z.abs() > 3
    return {
        "column": vcol,
        "anomaly_count": int(mask.sum()),
        "anomaly_pct": round(100 * mask.mean(), 2),
        "threshold": "|z-score| > 3",
    }
