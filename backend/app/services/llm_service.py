"""LLM integration + intent routing for the AI Data Analyst.

Design rule: the LLM only *selects* a validated analytics tool and *phrases*
the answer. All numbers come from analytics_engine - never from the LLM.
Works without an API key via a rule-based router (graceful degradation).
"""
import json
import logging
import re
from typing import Any

from app.config import get_settings
from app.services.analytics_engine import TOOLS, _json_safe
from app.utils.column_mapper import DatasetProfile

logger = logging.getLogger(__name__)
settings = get_settings()

TOOL_DESCRIPTIONS = {
    "kpis": "Overall business KPIs: totals, averages, growth",
    "summary": "Statistical summary of all columns (mean, std, min, max, missing)",
    "top_bottom": "Top or bottom N categories/products/regions by a metric",
    "group_aggregation": "Aggregate a metric (sum/mean/count) grouped by a category",
    "trend": "Time-series trend of a metric by day/week/month/quarter/year",
    "compare": "Compare metrics across categories or periods",
    "correlation": "Correlation between two numeric columns",
    "distribution": "Distribution of a column (histogram or value counts)",
    "filter": "Filter rows matching a condition and summarize the subset",
    "forecast": "Predict future values of a metric over time",
    "insights": "Generate automatic business insights and recommendations",
    "anomalies": "Detect unusual/outlier records in a numeric column",
}

# ---------------------------------------------------------------- rule-based router
def _contains_any(text: str, words: list[str]) -> bool:
    return any(w in text for w in words)


def rule_route(question: str, prof: DatasetProfile) -> tuple[str, dict[str, Any]]:
    q = question.lower()
    params: dict[str, Any] = {}

    # forecast
    if _contains_any(q, ["predict", "forecast", "next month", "next week", "future", "upcoming", "proyeksi"]):
        params["periods"] = 6
        m = re.search(r"(\d+)\s*(month|week|day|period|quarter|year)s?", q)
        if m:
            mult = {"day": "D", "week": "W", "month": "M", "quarter": "Q", "year": "Y",
                    "period": "M"}.get(m.group(2), "M")
            params["periods"] = min(int(m.group(1)), 24)
            params["freq"] = mult
        elif _contains_any(q, ["week"]):
            params["freq"] = "W"
        elif _contains_any(q, ["day"]):
            params["freq"] = "D"
        return "forecast", params

    # insights / recommendations
    if _contains_any(q, ["insight", "recommend", "improve", "advice", "finding", "suggest", "top five", "key "]):
        return "insights", params

    # anomalies / outliers
    if _contains_any(q, ["anomal", "outlier", "unusual", "spike", "drop", "decrease", "decline", "why did"]):
        if _contains_any(q, ["why", "reason", "cause"]):
            return "insights", params
        return "anomalies", params

    # correlation
    if _contains_any(q, ["correlat", "relationship between", "relate", "associated"]):
        return "correlation", params

    # trend / monthly / yearly
    if _contains_any(q, ["trend", "monthly", "yearly", "over time", "growth", "decrease", "increase", "compare"]):
        params["freq"] = "M"
        if "year" in q:
            params["freq"] = "Y"
        elif "week" in q:
            params["freq"] = "W"
        elif "day" in q:
            params["freq"] = "D"
        return "trend", params

    # top / bottom / best / worst / highest / lowest
    if _contains_any(q, ["top", "best", "highest", "lowest", "worst", "bottom", "leading", "underperform"]):
        params["direction"] = "bottom" if _contains_any(q, ["bottom", "worst", "lowest", "underperform"]) else "top"
        m = re.search(r"(?:top|bottom)\s+(\d+)", q)
        if m:
            params["n"] = int(m.group(1))
        # infer group column
        for role in ("product", "category", "region", "customer"):
            if _contains_any(q, [role]):
                c = prof.col(role)
                if c:
                    params["group_column"] = c
                break
        for role in ("revenue", "profit", "quantity", "cost"):
            if _contains_any(q, [role]):
                c = prof.col(role)
                if c:
                    params["value_column"] = c
                break
        return "top_bottom", params

    # distribution / count
    if _contains_any(q, ["distribution", "how many", "count", "spread"]):
        return "distribution", params

    # filter-like
    if _contains_any(q, ["filter", "only", "where", "which rows", "greater than", "less than"]):
        return "filter", params

    # summary/stats
    if _contains_any(q, ["statistic", "describe", "summary", "average", "mean", "std", "min", "max"]):
        return "summary", params

    # default: KPIs
    return "kpis", params


# ---------------------------------------------------------------- LLM routing
LLM_ROUTE_PROMPT = """You are a routing function for a business-intelligence tool.
Given a user question and the dataset schema, choose exactly ONE tool and parameters.

Available tools:
{tools}

Dataset columns (name | kind | role):
{schema}

Rules:
- All numbers are computed by tools; you only pick the tool and params.
- Respond ONLY with JSON: {{"tool": "<name>", "params": {{...}}, "answer_hint": "<one sentence>"}}
- params may include: group_column, value_column, date_column, column, column_a, column_b,
  aggregation (sum|mean|count|max|min|median|std), direction (top|bottom), n, freq (D|W|M|Q|Y),
  periods, op (equals|gt|gte|lt|lte|contains), value.
- Use actual column names from the schema. If unsure, use the most likely columns.

Question: {question}"""


def _get_llm():
    """Return a LangChain chat model or None."""
    try:
        if settings.llm_provider == "openai" and settings.openai_api_key:
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(model=settings.openai_model, api_key=settings.openai_api_key,
                              temperature=0)
        if settings.llm_provider == "gemini" and settings.gemini_api_key:
            from langchain_google_genai import ChatGoogleGenerativeAI
            return ChatGoogleGenerativeAI(model=settings.gemini_model,
                                          google_api_key=settings.gemini_api_key,
                                          temperature=0)
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM init failed: %s", exc)
    return None


def _schema_text(prof: DatasetProfile) -> str:
    lines = []
    for c in prof.columns[:60]:
        lines.append(f"{c.name} | {c.kind} | role={c.role or '-'}")
    return "\n".join(lines)


def llm_route(question: str, prof: DatasetProfile) -> tuple[str, dict[str, Any], str | None] | None:
    llm = _get_llm()
    if llm is None:
        return None
    tools_desc = "\n".join(f"- {name}: {desc}" for name, desc in TOOL_DESCRIPTIONS.items())
    prompt = LLM_ROUTE_PROMPT.format(tools=tools_desc, schema=_schema_text(prof), question=question)
    try:
        resp = llm.invoke(prompt)
        text = resp.content if hasattr(resp, "content") else str(resp)
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if not m:
            return None
        data = json.loads(m.group(0))
        tool = data.get("tool")
        if tool not in TOOLS:
            return None
        return tool, data.get("params") or {}, data.get("answer_hint")
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM routing failed, falling back to rules: %s", exc)
        return None


def llm_explain(question: str, tool: str, result: dict, hint: str | None) -> str | None:
    """Ask the LLM to write a human-friendly explanation of tool output."""
    llm = _get_llm()
    if llm is None:
        return None
    payload = json.dumps(_json_safe(result.get("result", result)), default=str)[:6000]
    prompt = f"""You are a senior business analyst. Answer the user's question using ONLY the computed results below.
Never invent numbers. If the data is insufficient, say so.

User question: {question}
Analysis tool: {tool}
Computed result (JSON): {payload}
{f'Context hint: {hint}' if hint else ''}

Write a concise, professional answer (2-5 sentences) with the key figures. Mention the tool used."""
    try:
        resp = llm.invoke(prompt)
        return (resp.content if hasattr(resp, "content") else str(resp)).strip()
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM explanation failed: %s", exc)
        return None


# ---------------------------------------------------------------- answer synthesis
def synthesize_answer(question: str, tool: str, params: dict, tool_out: dict,
                      llm_used: bool, hint: str | None = None) -> str:
    """Fallback explanation when no LLM is available (still accurate - from real data)."""
    res = tool_out.get("result", {})
    chart_note = " A chart has been generated for this analysis." if tool_out.get("chart") else ""
    if "error" in res:
        return f"I couldn't run that analysis: {res['error']}"
    if tool == "kpis":
        parts = []
        if res.get("total_revenue") is not None:
            parts.append(f"Total revenue: {res['total_revenue']:,.2f}")
        if res.get("total_profit") is not None:
            parts.append(f"Total profit: {res['total_profit']:,.2f}")
            if res.get("profit_margin_pct") is not None:
                parts.append(f"margin {res['profit_margin_pct']}%")
        if res.get("avg_order_value") is not None:
            parts.append(f"average order value {res['avg_order_value']:,.2f}")
        g = res.get("growth")
        if g:
            parts.append(f"{g['metric']} {g['direction']} {abs(g['change_pct'])}% between halves")
        return ("Key metrics — " + "; ".join(parts) + "." if parts else
                f"Dataset has {res.get('rows', 0):,} rows and {res.get('columns', 0)} columns.") + chart_note
    if tool in ("top_bottom", "group_aggregation"):
        rows = res.get("rows") or res
        if isinstance(rows, list) and rows:
            first = rows[0]
            metric_key = [k for k in first if k != (res.get("group_column") or list(first)[0])]
            gcol = res.get("group_column") or list(first)[0]
            mcol = metric_key[0] if metric_key else list(first)[-1]
            top = ", ".join(f"{r.get(gcol)} ({r.get(mcol):,.2f})" for r in rows[:5])
            direction = "Top" if res.get("direction", "top") == "top" else "Bottom"
            return f"{direction} results by {gcol}: {top}." + chart_note
        return "Aggregation completed." + chart_note
    if tool == "trend":
        rows = res if isinstance(res, list) else res.get("rows", [])
        if rows:
            first, last = rows[0], rows[-1]
            pk = [k for k in first if k != "period"]
            mcol = pk[0] if pk else list(first)[-1]
            change = float(last.get(mcol, 0)) - float(first.get(mcol, 0))
            direction = "rose" if change >= 0 else "fell"
            return (f"Trend ({res and 'by period'}): {first.get('period')} = {first.get(mcol):,.2f}, "
                    f"latest {last.get('period')} = {last.get(mcol):,.2f} — overall {direction} by {abs(change):,.2f}."
                    + chart_note)
        return "Trend analysis completed." + chart_note
    if tool == "forecast":
        f = res.get("forecast", [])
        if f:
            vals = [p[1] for p in f]
            return (f"Forecast ({res.get('frequency')}): next {len(f)} periods for '{res.get('metric')}' "
                    f"range from {min(vals):,.2f} to {max(vals):,.2f}; trend is {res.get('direction')}. "
                    + res.get("disclaimer", "") + chart_note)
        return "Forecast completed." + chart_note
    if tool == "insights":
        ins = res.get("insights", [])
        if ins:
            lines = [f"- {i['title']}: {i['detail']}" for i in ins[:8]]
            return "Generated insights:\n" + "\n".join(lines)
        return "No significant insights found."
    if tool == "correlation":
        return (f"Correlation between {res.get('column_a')} and {res.get('column_b')} "
                f"is r = {res.get('correlation')} (n={res.get('n_pairs')})." + chart_note)
    if tool == "distribution":
        return f"Distribution analysis for '{res.get('column')}' completed." + chart_note
    if tool == "filter":
        return (f"Filter {res.get('filter')} matched {res.get('matching_rows'):,} of "
                f"{res.get('total_rows'):,} rows ({res.get('pct')}%).")
    if tool == "anomalies":
        return (f"Detected {res.get('anomaly_count')} anomalies ({res.get('anomaly_pct')}%) "
                f"in '{res.get('column')}' using {res.get('threshold')}.")
    if tool == "summary":
        return "Statistical summary generated for all numeric columns."
    return "Analysis completed." + chart_note
