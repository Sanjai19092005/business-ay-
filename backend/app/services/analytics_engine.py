"""Core analytics engine.

All computations happen here in pandas/numpy - the LLM never computes numbers.
Tools are predefined and validated; no arbitrary code execution.
"""
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from app.utils.column_mapper import DatasetProfile

MAX_GROUPS = 15
MAX_ROWS_RESULT = 50


def _clean_series(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    if pd.isna(obj) if isinstance(obj, float) else False:
        return None
    return obj


def _result(data: Any, chart: go.Figure | None = None, note: str | None = None) -> dict:
    import json as _json

    out = {"result": _json.loads(_json.dumps(_json_safe(data), default=str))}
    if chart is not None:
        # to_json() produces guaranteed JSON-safe output (unlike to_plotly_json)
        out["chart"] = _json.loads(chart.to_json())
    if note:
        out["note"] = note
    return out


# ---------------------------------------------------------------- KPIs / overview
def compute_kpis(df: pd.DataFrame, prof: DatasetProfile) -> dict:
    """Detect common business metrics without assuming fixed column names."""
    kpis: dict[str, Any] = {"rows": int(len(df)), "columns": int(len(df.columns))}
    rev_col = prof.col("revenue")
    profit_col = prof.col("profit")
    qty_col = prof.col("quantity")
    cost_col = prof.col("cost")

    if rev_col:
        vals = _clean_series(df[rev_col]).dropna()
        kpis["revenue_column"] = rev_col
        kpis["total_revenue"] = float(vals.sum()) if len(vals) else None
        kpis["avg_order_value"] = float(vals.mean()) if len(vals) else None
        kpis["revenue_std"] = float(vals.std()) if len(vals) > 1 else None
    if profit_col:
        vals = _clean_series(df[profit_col]).dropna()
        kpis["profit_column"] = profit_col
        kpis["total_profit"] = float(vals.sum()) if len(vals) else None
        kpis["avg_profit"] = float(vals.mean()) if len(vals) else None
        if rev_col and len(vals):
            total_rev = _clean_series(df[rev_col]).sum()
            if total_rev:
                kpis["profit_margin_pct"] = round(100 * float(vals.sum()) / float(total_rev), 2)
    if cost_col:
        vals = _clean_series(df[cost_col]).dropna()
        kpis["cost_column"] = cost_col
        kpis["total_cost"] = float(vals.sum()) if len(vals) else None
    if qty_col:
        vals = _clean_series(df[qty_col]).dropna()
        kpis["quantity_column"] = qty_col
        kpis["total_quantity"] = float(vals.sum()) if len(vals) else None

    # Growth: compare first vs second half of date-ordered data if possible
    date_col = prof.col("date")
    metric_col = rev_col or profit_col
    if date_col and metric_col:
        growth = compute_growth(df, prof)
        if growth:
            kpis["growth"] = growth
    return _json_safe(kpis)


def compute_growth(df: pd.DataFrame, prof: DatasetProfile) -> dict | None:
    date_col = prof.col("date")
    metric_col = prof.col("revenue") or prof.col("profit") or (prof.numeric_cols[0] if prof.numeric_cols else None)
    if not date_col or not metric_col:
        return None
    d = df[[date_col, metric_col]].copy()
    d[date_col] = pd.to_datetime(d[date_col], errors="coerce")
    d[metric_col] = _clean_series(d[metric_col])
    d = d.dropna()
    if len(d) < 4:
        return None
    d = d.sort_values(date_col)
    mid = len(d) // 2
    first, second = d.iloc[:mid], d.iloc[mid:]
    a, b = float(first[metric_col].sum()), float(second[metric_col].sum())
    if a == 0:
        return None
    return {
        "metric": metric_col,
        "first_half_total": a,
        "second_half_total": b,
        "change_pct": round(100 * (b - a) / abs(a), 2),
        "direction": "up" if b > a else "down",
    }


def statistical_summary(df: pd.DataFrame) -> dict:
    num = df.select_dtypes(include=[np.number])
    desc = num.describe().T if len(num.columns) else pd.DataFrame()
    summary = {
        "numeric": {
            col: {
                "count": int(desc.loc[col, "count"]) if col in desc.index else 0,
                "mean": float(desc.loc[col, "mean"]) if col in desc.index else None,
                "std": float(desc.loc[col, "std"]) if col in desc.index else None,
                "min": float(desc.loc[col, "min"]) if col in desc.index else None,
                "25%": float(desc.loc[col, "25%"]) if col in desc.index else None,
                "50%": float(desc.loc[col, "50%"]) if col in desc.index else None,
                "75%": float(desc.loc[col, "75%"]) if col in desc.index else None,
                "max": float(desc.loc[col, "max"]) if col in desc.index else None,
            }
            for col in num.columns
        },
        "missing_values": {str(c): int(df[c].isna().sum()) for c in df.columns if df[c].isna().sum() > 0},
        "duplicates": int(df.duplicated().sum()),
    }
    return _json_safe(summary)


# ---------------------------------------------------------------- AI tools
# Each tool: (df, prof, params) -> dict(result, chart?, note?)

def _value_col(df, prof, params) -> tuple[str | None, str | None]:
    """Resolve which numeric column to aggregate."""
    explicit = params.get("value_column")
    if explicit and explicit in df.columns and pd.api.types.is_numeric_dtype(df[explicit]):
        return explicit, None
    for role in ("revenue", "profit", "quantity", "cost"):
        c = prof.col(role)
        if c and c in df.columns:
            return c, role
    nums = [c for c in prof.numeric_cols if c in df.columns]
    return (nums[0], None) if nums else (None, None)


def _group_col(df, prof, params) -> tuple[str | None, str | None]:
    explicit = params.get("group_column")
    if explicit and explicit in df.columns:
        return explicit, None
    for role in ("product", "category", "region", "customer"):
        c = prof.col(role)
        if c and c in df.columns:
            return c, role
    cats = prof.categorical_cols
    return (cats[0], None) if cats else (None, None)


def _date_col(df, prof, params) -> tuple[str | None, str | None]:
    explicit = params.get("date_column")
    if explicit and explicit in df.columns:
        return explicit, None
    c = prof.col("date")
    if c and c in df.columns:
        return c, "date"
    if prof.datetime_cols:
        return prof.datetime_cols[0], None
    return None, None


def tool_kpis(df, prof, params):
    return _result(compute_kpis(df, prof))


def tool_summary(df, prof, params):
    return _result(statistical_summary(df))


def tool_top_bottom(df, prof, params):
    """Top or bottom N groups by aggregated metric."""
    direction = params.get("direction", "top")
    n = min(int(params.get("n", 5)), MAX_GROUPS)
    gcol, grole = _group_col(df, prof, params)
    vcol, vrole = _value_col(df, prof, params)
    if not gcol or not vcol:
        return _result({"error": "Need at least one categorical and one numeric column"})

    agg = params.get("aggregation", "sum")
    if agg not in ("sum", "mean", "count", "max", "min"):
        agg = "sum"
    work = df[[gcol, vcol]].copy()
    work[vcol] = _clean_series(work[vcol])
    work = work.dropna(subset=[gcol])
    if vcol != gcol:
        work = work.dropna(subset=[vcol])
    grouped = work.groupby(gcol)[vcol].agg(agg).reset_index()
    grouped.columns = [gcol, f"{agg}_{vcol}"]
    grouped = grouped.sort_values(f"{agg}_{vcol}", ascending=(direction == "bottom"))
    top = grouped.head(n)

    fig = go.Figure(go.Bar(
        x=top[gcol].astype(str), y=top[f"{agg}_{vcol}"],
        marker_color="#4C8BF5" if direction == "top" else "#E5534B",
    ))
    fig.update_layout(title=f"{'Top' if direction=='top' else 'Bottom'} {n} {gcol} by {agg} of {vcol}",
                      xaxis_title=gcol, yaxis_title=f"{agg}({vcol})", height=380)
    return _result(
        {"group_column": gcol, "value_column": vcol, "aggregation": agg, "direction": direction,
         "rows": top.to_dict(orient="records")},
        chart=fig,
    )


def tool_group_agg(df, prof, params):
    """Aggregate a metric by a category with a chosen function."""
    gcol, _ = _group_col(df, prof, params)
    vcol, _ = _value_col(df, prof, params)
    if not gcol or not vcol:
        return _result({"error": "Need at least one categorical and one numeric column"})
    agg = params.get("aggregation", "sum")
    if agg not in ("sum", "mean", "count", "max", "min", "median", "std"):
        agg = "sum"
    work = df[[gcol, vcol]].copy()
    work[vcol] = _clean_series(work[vcol])
    work = work.dropna()
    if work[gcol].nunique() > MAX_GROUPS:
        top_cats = work[gcol].value_counts().head(MAX_GROUPS).index
        work = work[work[gcol].isin(top_cats)]
    grouped = work.groupby(gcol)[vcol].agg(agg).reset_index().sort_values(vcol, ascending=False)
    grouped.columns = [gcol, f"{agg}_{vcol}"]

    fig = go.Figure(go.Bar(x=grouped[gcol].astype(str), y=grouped.iloc[:, 1], marker_color="#7C5CFF"))
    fig.update_layout(title=f"{agg.title()} of {vcol} by {gcol}", height=380)
    return _result(grouped.to_dict(orient="records"), chart=fig)


def tool_trend(df, prof, params):
    """Time series trend of a metric aggregated by day/week/month/quarter/year."""
    dcol, _ = _date_col(df, prof, params)
    vcol, _ = _value_col(df, prof, params)
    if not dcol or not vcol:
        return _result({"error": "Need a date column and a numeric column for trends"})
    freq = params.get("freq", "M")
    freq_map = {"D": "D", "W": "W", "M": "M", "Q": "Q", "Y": "Y", "day": "D", "week": "W",
                "month": "M", "quarter": "Q", "year": "Y"}
    freq = freq_map.get(str(freq), "M")

    work = df[[dcol, vcol]].copy()
    work[dcol] = pd.to_datetime(work[dcol], errors="coerce")
    work[vcol] = _clean_series(work[vcol])
    work = work.dropna()
    if work.empty:
        return _result({"error": "No valid date/value pairs"})
    agg = params.get("aggregation", "sum")
    work["period"] = work[dcol].dt.to_period(freq)
    grouped = work.groupby("period")[vcol].agg(agg).reset_index()
    grouped["period"] = grouped["period"].astype(str)

    fig = go.Figure(go.Scatter(x=grouped["period"], y=grouped[vcol], mode="lines+markers",
                               line=dict(color="#4C8BF5", width=2)))
    fig.update_layout(title=f"{agg.title()} {vcol} trend ({freq})", height=380,
                      xaxis_title="Period", yaxis_title=vcol)
    return _result(grouped.to_dict(orient="records"), chart=fig,
                   note="Aggregation: " + agg)


def tool_compare_periods(df, prof, params):
    """Compare metric totals across top categories or across time halves/months."""
    return tool_group_agg(df, prof, {**params, "aggregation": params.get("aggregation", "sum")})


def tool_correlation(df, prof, params):
    """Pearson correlation between two numeric columns."""
    nums = [c for c in prof.numeric_cols if c in df.columns]
    a = params.get("column_a")
    b = params.get("column_b")
    if a not in nums or b not in nums:
        if len(nums) < 2:
            return _result({"error": "Need at least two numeric columns"})
        a, b = nums[0], nums[1]
    pair = df[[a, b]].apply(pd.to_numeric, errors="coerce").dropna()
    if len(pair) < 3:
        return _result({"error": "Not enough overlapping data"})
    corr = float(pair[a].corr(pair[b]))
    fig = go.Figure(go.Scatter(x=pair[a], y=pair[b], mode="markers",
                               marker=dict(color="#7C5CFF", opacity=0.5)))
    fig.update_layout(title=f"{a} vs {b} (r={corr:.3f})", height=380,
                      xaxis_title=a, yaxis_title=b)
    return _result({"column_a": a, "column_b": b, "correlation": round(corr, 4),
                    "n_pairs": int(len(pair))}, chart=fig)


def tool_distribution(df, prof, params):
    """Value distribution of a column (histogram for numeric, counts for categorical)."""
    col = params.get("column")
    if col not in df.columns:
        cats = prof.categorical_cols
        col = cats[0] if cats else (prof.columns[0].name if prof.columns else None)
    if not col:
        return _result({"error": "No usable column"})
    s = df[col]
    if pd.api.types.is_numeric_dtype(s):
        vals = pd.to_numeric(s, errors="coerce").dropna()
        fig = go.Figure(go.Histogram(x=vals, nbinsx=30, marker_color="#4C8BF5"))
        fig.update_layout(title=f"Distribution of {col}", height=380, xaxis_title=col)
        return _result({"column": col, "count": int(len(vals)), "mean": float(vals.mean()),
                        "std": float(vals.std()), "min": float(vals.min()), "max": float(vals.max())},
                       chart=fig)
    counts = s.value_counts().head(MAX_GROUPS)
    fig = go.Figure(go.Bar(x=counts.index.astype(str), y=counts.values, marker_color="#00B894"))
    fig.update_layout(title=f"Distribution of {col}", height=380, xaxis_title=col,
                      yaxis_title="Count", xaxis_tickangle=-30)
    return _result({"column": col, "counts": counts.to_dict()}, chart=fig)


def tool_filter(df, prof, params):
    """Filter rows by column condition, then summarize counts and metrics."""
    col = params.get("column")
    op = params.get("op", "equals")
    value = params.get("value")
    if not col or col not in df.columns:
        return _result({"error": "column required and must exist"})
    s = df[col]
    if pd.api.types.is_numeric_dtype(s):
        s_num = pd.to_numeric(s, errors="coerce")
        try:
            v = float(value)
        except (TypeError, ValueError):
            return _result({"error": "value must be numeric for numeric column"})
        mask = {"equals": s_num == v, "gt": s_num > v, "gte": s_num >= v,
                "lt": s_num < v, "lte": s_num <= v}.get(op)
        if mask is None:
            return _result({"error": f"Unknown op '{op}'"})
        sub = df[mask.fillna(False)]
    else:
        sval = str(value).lower()
        if op in ("equals", "=="):
            mask = s.astype(str).str.lower() == sval
        elif op in ("contains",):
            mask = s.astype(str).str.lower().str.contains(sval, regex=False)
        elif op in ("ne", "!="):
            mask = s.astype(str).str.lower() != sval
        else:
            return _result({"error": f"Unknown op '{op}' for text column"})
        sub = df[mask.fillna(False)]
    summary = {"filter": {"column": col, "op": op, "value": value},
               "matching_rows": int(len(sub)),
               "total_rows": int(len(df)),
               "pct": round(100 * len(sub) / len(df), 2) if len(df) else 0}
    if len(sub):
        kpis = compute_kpis(sub, prof)
        summary["kpis_on_subset"] = kpis
    return _result(summary)


def tool_forecast(df, prof, params):
    """Linear-trend forecast of a metric over time (or row order)."""
    from app.services.forecasting import forecast_series

    dcol, _ = _date_col(df, prof, params)
    vcol, _ = _value_col(df, prof, params)
    if not vcol:
        return _result({"error": "No numeric column available for forecasting"})
    periods = min(int(params.get("periods", 6)), 24)
    freq = params.get("freq", "M")
    result = forecast_series(df, dcol, vcol, periods=periods, freq=freq)
    if "error" in result:
        return _result(result)
    hist = result["history"]
    pred = result["forecast"]
    fig = go.Figure()
    fig.add_scatter(x=[p[0] for p in hist], y=[p[1] for p in hist], mode="lines+markers",
                    name="Historical", line=dict(color="#4C8BF5"))
    fig.add_scatter(x=[p[0] for p in pred], y=[p[1] for p in pred], mode="lines+markers",
                    name="Forecast", line=dict(color="#E5534B", dash="dash"))
    fig.update_layout(title=f"Forecast of {vcol}", height=380, legend=dict(orientation="h"))
    return _result(result, chart=fig,
                   note="Forecast is a statistical estimate, not a guarantee.")


def tool_insights(df, prof, params):
    from app.services.insights import generate_insights

    insights = generate_insights(df, prof)
    return _result({"insights": insights})


def tool_missing_anomalies(df, prof, params):
    """Basic anomaly detection on the main numeric column via z-score/IQR."""
    vcol, _ = _value_col(df, prof, params)
    if not vcol:
        return _result({"error": "No numeric column"})
    vals = _clean_series(df[vcol]).dropna()
    if len(vals) < 10:
        return _result({"error": "Need at least 10 numeric values for anomaly detection"})
    q1, q3 = vals.quantile(0.25), vals.quantile(0.75)
    iqr = q3 - q1
    lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    anomalies = df[(pd.to_numeric(df[vcol], errors="coerce") < lower) |
                   (pd.to_numeric(df[vcol], errors="coerce") > upper)]
    out = {"column": vcol, "bounds": [float(lower), float(upper)],
           "threshold": "IQR (1.5x interquartile range)",
           "anomaly_count": int(len(anomalies)),
           "anomaly_pct": round(100 * len(anomalies) / len(df), 2),
           "sample_anomalies": anomalies.head(10).to_dict(orient="records")}
    return _result(out)


TOOLS = {
    "kpis": tool_kpis,
    "summary": tool_summary,
    "top_bottom": tool_top_bottom,
    "group_aggregation": tool_group_agg,
    "trend": tool_trend,
    "compare": tool_compare_periods,
    "correlation": tool_correlation,
    "distribution": tool_distribution,
    "filter": tool_filter,
    "forecast": tool_forecast,
    "insights": tool_insights,
    "anomalies": tool_missing_anomalies,
}
