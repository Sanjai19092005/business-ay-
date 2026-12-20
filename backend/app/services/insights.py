"""Automated business insight generation.

Every insight is grounded in actual computed values - no hallucination.
"""
from typing import Any

import pandas as pd

from app.services.analytics_engine import (
    compute_growth,
    compute_kpis,
    statistical_summary,
    _clean_series,
)
from app.utils.column_mapper import DatasetProfile

SEVERITY_POSITIVE = "positive"
SEVERITY_NEGATIVE = "negative"
SEVERITY_NEUTRAL = "neutral"
SEVERITY_RISK = "risk"


def generate_insights(df: pd.DataFrame, prof: DatasetProfile) -> list[dict[str, Any]]:
    insights: list[dict[str, Any]] = []
    kpis = compute_kpis(df, prof)
    rev_col = prof.col("revenue")
    prof_col = prof.col("profit")
    prod_col = prof.col("product")
    cat_col = prof.col("category")
    reg_col = prof.col("region")
    cust_col = prof.col("customer")
    date_col = prof.col("date")

    # --- Concentration / top performer ---
    group_col = prod_col or cat_col
    if group_col and rev_col:
        work = df[[group_col, rev_col]].copy()
        work[rev_col] = _clean_series(work[rev_col])
        work = work.dropna()
        if work[group_col].nunique() > 1:
            totals = work.groupby(group_col)[rev_col].sum().sort_values(ascending=False)
            total = totals.sum()
            if total:
                top_name, top_val = totals.index[0], float(totals.iloc[0])
                share = 100 * top_val / float(total)
                insights.append({
                    "type": "top_performer", "severity": SEVERITY_POSITIVE,
                    "title": f"{group_col} '{top_name}' leads with {rev_col}",
                    "detail": f"'{top_name}' contributes {top_val:,.2f} ({share:.1f}% of total {rev_col}).",
                    "metric": {"column": rev_col, "group": str(top_name), "value": top_val, "share_pct": round(share, 2)},
                })
                bottom_name, bottom_val = totals.index[-1], float(totals.iloc[-1])
                insights.append({
                    "type": "underperformer", "severity": SEVERITY_NEGATIVE,
                    "title": f"{group_col} '{bottom_name}' is lowest on {rev_col}",
                    "detail": f"'{bottom_name}' totals only {bottom_val:,.2f} ({100*bottom_val/float(total):.1f}% of total).",
                    "metric": {"column": rev_col, "group": str(bottom_name), "value": bottom_val},
                })

    # --- Regional / categorical spread ---
    spread_col = reg_col or cat_col
    if spread_col and spread_col != group_col and rev_col:
        work = df[[spread_col, rev_col]].copy()
        work[rev_col] = _clean_series(work[rev_col])
        work = work.dropna()
        if work[spread_col].nunique() > 1:
            totals = work.groupby(spread_col)[rev_col].sum().sort_values(ascending=False)
            best, worst = totals.index[0], totals.index[-1]
            if float(totals.iloc[0]) != float(totals.iloc[-1]):
                insights.append({
                    "type": "regional_gap", "severity": SEVERITY_NEUTRAL,
                    "title": f"Performance gap across {spread_col}",
                    "detail": f"Best '{best}' = {totals.iloc[0]:,.2f}; worst '{worst}' = {totals.iloc[-1]:,.2f}.",
                    "metric": {"best": str(best), "worst": str(worst),
                               "best_value": float(totals.iloc[0]), "worst_value": float(totals.iloc[-1])},
                })

    # --- Profitability ---
    if prof_col and rev_col and kpis.get("total_profit") is not None:
        margin = kpis.get("profit_margin_pct")
        if margin is not None:
            sev = SEVERITY_POSITIVE if margin > 15 else SEVERITY_RISK if margin < 5 else SEVERITY_NEUTRAL
            insights.append({
                "type": "profitability", "severity": sev,
                "title": f"Overall profit margin is {margin}%",
                "detail": f"Total {prof_col}: {kpis['total_profit']:,.2f} on {kpis.get('total_revenue', 0):,.2f} {rev_col}.",
                "metric": {"profit_margin_pct": margin, "total_profit": kpis["total_profit"]},
            })
        # negative-profit rows
        neg = df[pd.to_numeric(df[prof_col], errors="coerce") < 0]
        if len(neg):
            insights.append({
                "type": "loss_making", "severity": SEVERITY_RISK,
                "title": f"{len(neg)} rows have negative {prof_col}",
                "detail": f"{100*len(neg)/len(df):.1f}% of records are loss-making on '{prof_col}'.",
                "metric": {"count": int(len(neg)), "pct": round(100*len(neg)/len(df), 2)},
            })

    # --- Trend / growth ---
    growth = compute_growth(df, prof)
    if growth:
        sev = SEVERITY_POSITIVE if growth["change_pct"] > 0 else SEVERITY_NEGATIVE
        insights.append({
            "type": "trend", "severity": sev,
            "title": f"{growth['metric']} is {growth['direction']} across halves",
            "detail": f"First half: {growth['first_half_total']:,.2f} → second half: {growth['second_half_total']:,.2f} ({growth['change_pct']:+.1f}%).",
            "metric": growth,
        })

    # --- Missing data / duplicates ---
    if prof.n_missing:
        insights.append({
            "type": "data_quality", "severity": SEVERITY_RISK,
            "title": f"{prof.n_missing:,} missing values detected",
            "detail": "Missing data can bias aggregates; consider cleaning before modeling.",
            "metric": {"missing_cells": prof.n_missing},
        })
    if prof.n_duplicates:
        insights.append({
            "type": "data_quality", "severity": SEVERITY_NEUTRAL,
            "title": f"{prof.n_duplicates:,} duplicate rows detected",
            "detail": "Duplicates may inflate totals; verify before reporting.",
            "metric": {"duplicates": prof.n_duplicates},
        })

    # --- Concentration risk ---
    if group_col and cust_col and rev_col:
        work = df[[cust_col, rev_col]].copy()
        work[rev_col] = _clean_series(work[rev_col])
        work = work.dropna()
        if work[cust_col].nunique() > 5:
            totals = work.groupby(cust_col)[rev_col].sum().sort_values(ascending=False)
            top3_share = 100 * totals.head(3).sum() / totals.sum() if totals.sum() else 0
            if top3_share > 50:
                insights.append({
                    "type": "concentration_risk", "severity": SEVERITY_RISK,
                    "title": f"Revenue concentrated in top {cust_col}s",
                    "detail": f"Top 3 {cust_col}s drive {top3_share:.1f}% of {rev_col}.",
                    "metric": {"top3_share_pct": round(top3_share, 2)},
                })

    # --- Recommendations ---
    recs = []
    if any(i["severity"] == SEVERITY_RISK for i in insights):
        recs.append("Investigate loss-making records and data-quality issues first.")
    if group_col and rev_col:
        recs.append(f"Review marketing/support for top and bottom '{group_col}' performers.")
    if growth and growth["change_pct"] < 0:
        recs.append("Analyze the period of decline: check region, product mix and discounting.")
    if date_col:
        recs.append("Use the forecast trend to plan inventory and staffing for upcoming periods.")
    for i, r in enumerate(recs[:4]):
        insights.append({
            "type": "recommendation", "severity": SEVERITY_NEUTRAL,
            "title": f"Recommendation {i+1}",
            "detail": r,
            "metric": {},
        })

    return insights[:15]
