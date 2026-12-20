"""PDF report generation with ReportLab."""
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.config import get_settings
from app.services.analytics_engine import compute_kpis, statistical_summary
from app.services.insights import generate_insights
from app.utils.column_mapper import DatasetProfile

settings = get_settings()

ACCENT = colors.HexColor("#4C8BF5")
DARK = colors.HexColor("#1A2233")
GREY = colors.HexColor("#6B7280")


def _kpi_table(kpis: dict) -> Table:
    items = []
    label_map = {
        "total_revenue": "Total Revenue", "total_profit": "Total Profit",
        "avg_order_value": "Avg Order Value", "total_cost": "Total Cost",
        "total_quantity": "Total Quantity", "profit_margin_pct": "Profit Margin %",
    }
    for key, label in label_map.items():
        if kpis.get(key) is not None:
            v = kpis[key]
            items.append((label, f"{v:,.2f}" if isinstance(v, float) else str(v)))
    g = kpis.get("growth")
    if g:
        items.append((f"Growth ({g['metric']})", f"{g['change_pct']:+.1f}%"))
    items.append(("Rows", f"{kpis.get('rows', 0):,}"))
    items.append(("Columns", str(kpis.get("columns", 0))))

    data = [[Paragraph("<b>Metric</b>", _ST_B), Paragraph("<b>Value</b>", _ST_B)]]
    for k, v in items:
        data.append([Paragraph(k, _ST), Paragraph(v, _ST)])
    t = Table(data, colWidths=[8 * cm, 8 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), ACCENT),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E5E7EB")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFF")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def _summary_table(summary: dict) -> Table:
    num = summary.get("numeric", {})
    cols = list(num.keys())[:6]
    if not cols:
        return Paragraph("No numeric columns for statistical summary.", _ST)
    header = ["Column", "Mean", "Std", "Min", "Max"]
    data = [[Paragraph(f"<b>{h}</b>", _ST_B) for h in header]]
    for c in cols:
        s = num[c]
        data.append([Paragraph(c, _ST),
                     Paragraph(f"{s['mean']:,.2f}" if s["mean"] is not None else "-", _ST),
                     Paragraph(f"{s['std']:,.2f}" if s["std"] is not None else "-", _ST),
                     Paragraph(f"{s['min']:,.2f}" if s["min"] is not None else "-", _ST),
                     Paragraph(f"{s['max']:,.2f}" if s["max"] is not None else "-", _ST)])
    t = Table(data, colWidths=[4 * cm, 3.2 * cm, 3.2 * cm, 3.2 * cm, 3.2 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), DARK),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E5E7EB")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFF")]),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


_ST = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=13, textColor=DARK)
_ST_B = ParagraphStyle("bold", fontName="Helvetica-Bold", fontSize=9, leading=13, textColor=colors.white)
_H1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=20, leading=26, textColor=DARK)
_H2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=13, leading=18, textColor=ACCENT,
                     spaceBefore=14, spaceAfter=6)
_META = ParagraphStyle("meta", fontName="Helvetica", fontSize=9, leading=12, textColor=GREY)


def generate_report(df: pd.DataFrame, prof: DatasetProfile, dataset_name: str,
                    user_name: str, output_path: Path | None = None) -> Path:
    if output_path is None:
        settings.report_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        output_path = settings.report_dir / f"report_{dataset_name}_{stamp}.pdf".replace(" ", "_")[:180]

    kpis = compute_kpis(df, prof)
    summary = statistical_summary(df)
    insights = generate_insights(df, prof)

    story = []
    story.append(Paragraph("AI-Powered Business Intelligence Report", _H1))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        f"<b>Dataset:</b> {dataset_name} &nbsp;|&nbsp; <b>Prepared for:</b> {user_name} &nbsp;|&nbsp; "
        f"<b>Date:</b> {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} &nbsp;|&nbsp; "
        f"<b>Rows:</b> {len(df):,} &nbsp;|&nbsp; <b>Columns:</b> {len(df.columns)}", _META))
    story.append(Spacer(1, 10))

    story.append(Paragraph("1. Business KPIs", _H2))
    story.append(_kpi_table(kpis))

    story.append(Paragraph("2. Dataset Overview", _H2))
    cols_data = [[Paragraph("<b>Column</b>", _ST_B), Paragraph("<b>Type</b>", _ST_B),
                  Paragraph("<b>Missing</b>", _ST_B), Paragraph("<b>Unique</b>", _ST_B)]]
    for c in prof.columns[:25]:
        cols_data.append([Paragraph(c.name, _ST), Paragraph(c.kind, _ST),
                          Paragraph(str(c.missing), _ST), Paragraph(str(c.unique), _ST)])
    t = Table(cols_data, colWidths=[5 * cm, 3 * cm, 3 * cm, 3 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), DARK),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E5E7EB")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFF")]),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t)

    story.append(Paragraph("3. Statistical Summary", _H2))
    story.append(_summary_table(summary))

    story.append(Paragraph("4. AI-Generated Business Insights", _H2))
    for i, ins in enumerate(insights, 1):
        story.append(Paragraph(f"<b>{i}. {ins['title']}</b> [{ins['severity'].upper()}]", _ST))
        story.append(Paragraph(ins["detail"], _ST))
        story.append(Spacer(1, 4))

    story.append(Paragraph("5. Recommendations", _H2))
    recs = [i for i in insights if i["type"] == "recommendation"]
    for r in recs:
        story.append(Paragraph(f"• {r['detail']}", _ST))
    if not recs:
        story.append(Paragraph("• Continue monitoring KPIs and refresh this report after new data arrives.", _ST))

    story.append(Spacer(1, 16))
    story.append(Paragraph(
        "<i>This report was generated automatically by the AI-Powered Business Intelligence Analyst. "
        "All figures are computed directly from the uploaded dataset. Forecasts and insights are "
        "estimates for decision support and do not guarantee future outcomes.</i>", _META))

    doc = SimpleDocTemplate(str(output_path), pagesize=A4,
                            leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm,
                            title=f"BI Report - {dataset_name}")
    doc.build(story)
    return output_path
