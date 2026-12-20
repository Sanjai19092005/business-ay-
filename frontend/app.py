"""AI-Powered Business Intelligence Analyst - Streamlit frontend."""
import os

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

import api_client as api
from api_client import ApiError

st.set_page_config(page_title="BI Analyst", page_icon="📊", layout="wide",
                   initial_sidebar_state="expanded")

# ---------------------------------------------------------------- theme
st.markdown("""
<style>
  .stApp { background: #F6F7FB; }
  section[data-testid="stSidebar"] {
      background: linear-gradient(180deg, #101828 0%, #1D2939 100%);
  }
  section[data-testid="stSidebar"] * { color: #E4E7EC !important; }
  .brand { font-size: 1.35rem; font-weight: 800; color: #7C5CFF;
           letter-spacing: -0.5px; padding: 0.4rem 0 0.8rem 0; }
  .kpi-card {
      background: #fff; border: 1px solid #E5E7EB; border-radius: 14px;
      padding: 1rem 1.2rem; box-shadow: 0 1px 3px rgba(16,24,40,.06);
  }
  .kpi-label { font-size: .78rem; color: #667085; text-transform: uppercase;
               letter-spacing: .5px; }
  .kpi-value { font-size: 1.5rem; font-weight: 800; color: #101828; }
  .chat-user { background:#4C8BF5; color:#fff; border-radius:14px 14px 4px 14px;
               padding:.6rem .9rem; margin:.4rem 0 .4rem 20%; max-width:80%; }
  .chat-bot { background:#fff; border:1px solid #E5E7EB; border-radius:14px 14px 14px 4px;
              padding:.7rem .9rem; margin:.4rem 20% .4rem 0; max-width:80%;
              box-shadow:0 1px 2px rgba(16,24,40,.05); }
  .sev-positive { color:#067647; font-weight:700; }
  .sev-negative, .sev-risk { color:#B42318; font-weight:700; }
  .sev-neutral { color:#475467; font-weight:700; }
  h1, h2, h3 { color:#101828; letter-spacing:-.3px; }
</style>
""", unsafe_allow_html=True)

SECTIONS = ["Overview", "Upload Dataset", "Data Explorer", "AI Data Analyst",
            "Business Insights", "Predictive Analytics", "Reports",
            "Analysis History", "User Profile"]


# ---------------------------------------------------------------- auth helpers
def require_auth():
    if "token" not in st.session_state:
        st.session_state.pop("user", None)
        render_login()
        st.stop()


def render_login():
    st.markdown("<div class='brand'>📊 AI Business Intelligence Analyst</div>",
                unsafe_allow_html=True)
    tab_login, tab_reg = st.tabs(["Sign In", "Create Account"])

    with tab_login:
        with st.form("login_form"):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            if st.form_submit_button("Sign In", use_container_width=True):
                try:
                    tok = api.login(email.strip(), password)
                    st.session_state["token"] = tok["access_token"]
                    st.session_state["user"] = api.me(tok["access_token"])
                    st.rerun()
                except ApiError as e:
                    st.error(f"Login failed: {e.detail}")
                except requests.RequestException:
                    st.error("Cannot reach backend. Is the API running on port 8000?")

    with tab_reg:
        with st.form("register_form"):
            name = st.text_input("Full name")
            email = st.text_input("Email", key="reg_email")
            pw = st.text_input("Password", type="password")
            pw2 = st.text_input("Confirm password", type="password")
            if st.form_submit_button("Create Account", use_container_width=True):
                try:
                    api.register(name.strip(), email.strip(), pw, pw2)
                    tok = api.login(email.strip(), pw)
                    st.session_state["token"] = tok["access_token"]
                    st.session_state["user"] = api.me(tok["access_token"])
                    st.success("Account created — welcome!")
                    st.rerun()
                except ApiError as e:
                    st.error(f"Registration failed: {e.detail}")
                except requests.RequestException:
                    st.error("Cannot reach backend. Is the API running on port 8000?")


def sidebar_nav():
    with st.sidebar:
        st.markdown("<div class='brand'>📊 BI Analyst</div>", unsafe_allow_html=True)
        user = st.session_state.get("user", {})
        st.caption(f"Signed in as **{user.get('full_name', 'User')}**")
        section = st.radio("Navigate", SECTIONS + ["Logout"], label_visibility="collapsed")
        st.divider()
        st.caption("AI-Powered Business Intelligence")
        st.caption("v1.0 · FastAPI + Streamlit")
    return section


def dataset_picker():
    """Return (dataset_id, dataset_name) or (None, None)."""
    try:
        ds_list = api.list_datasets(st.session_state["token"])
    except (ApiError, requests.RequestException) as e:
        st.error(f"Could not load datasets: {getattr(e, 'detail', e)}")
        return None, None
    if not ds_list:
        st.info("No datasets yet — upload one in **Upload Dataset**.")
        return None, None
    names = {f"{d['dataset_name']} (#{d['id']})": d for d in ds_list}
    choice = st.selectbox("Select dataset", list(names.keys()))
    d = names[choice]
    return d["id"], d["dataset_name"]


def render_chart(chart_json):
    if not chart_json:
        return
    try:
        fig = go.Figure(chart_json)
        fig.update_layout(height=380, margin=dict(l=40, r=20, t=50, b=40),
                          plot_bgcolor="white", paper_bgcolor="white")
        st.plotly_chart(fig, use_container_width=True)
    except Exception:  # noqa: BLE001
        st.warning("Could not render chart.")


def kpi_cards(kpis: dict):
    cards = []
    if kpis.get("total_revenue") is not None:
        cards.append(("Total Revenue", f"{kpis['total_revenue']:,.0f}"))
    if kpis.get("total_profit") is not None:
        cards.append(("Total Profit", f"{kpis['total_profit']:,.0f}"))
    if kpis.get("profit_margin_pct") is not None:
        cards.append(("Profit Margin", f"{kpis['profit_margin_pct']}%"))
    if kpis.get("avg_order_value") is not None:
        cards.append(("Avg Order Value", f"{kpis['avg_order_value']:,.2f}"))
    if kpis.get("total_quantity") is not None:
        cards.append(("Total Quantity", f"{kpis['total_quantity']:,.0f}"))
    cards.append(("Rows", f"{kpis.get('rows', 0):,}"))
    cols = st.columns(min(len(cards), 4))
    for i, (label, value) in enumerate(cards):
        with cols[i % len(cols)]:
            st.markdown(f"<div class='kpi-card'><div class='kpi-label'>{label}</div>"
                        f"<div class='kpi-value'>{value}</div></div>", unsafe_allow_html=True)


# ---------------------------------------------------------------- sections
def page_overview():
    st.header("📈 Overview")
    ds_id, ds_name = dataset_picker()
    if ds_id is None:
        return
    try:
        data = api.overview(st.session_state["token"], ds_id)
    except (ApiError, requests.RequestException) as e:
        st.error(f"Failed to load overview: {getattr(e, 'detail', e)}")
        return
    kpis = data.get("kpis", {})
    st.subheader(ds_name)
    kpi_cards(kpis)
    g = kpis.get("growth")
    if g:
        delta = g["change_pct"]
        st.metric(f"{g['metric']} growth (2nd half vs 1st)",
                  f"{g['second_half_total']:,.2f}",
                  delta=f"{delta:+.1f}%", delta_color="normal")
    prof = data.get("profile", {})
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Rows", f"{prof.get('n_rows', kpis.get('rows', 0)):,}")
    c2.metric("Columns", prof.get("n_cols", kpis.get("columns", 0)))
    c3.metric("Missing cells", f"{prof.get('n_missing', 0):,}")
    c4.metric("Duplicate rows", f"{prof.get('n_duplicates', 0):,}")


def page_upload():
    st.header("📤 Upload Dataset")
    st.caption("CSV or Excel (.xlsx/.xls), max 25 MB.")
    up = st.file_uploader("Choose a file", type=["csv", "xlsx", "xls"],
                          accept_multiple_files=False)
    if up is not None:
        tmp = f"/tmp/{up.name}"
        with open(tmp, "wb") as f:
            f.write(up.getbuffer())
        try:
            with st.spinner("Uploading and profiling…"):
                ds = api.upload_dataset(st.session_state["token"], tmp, up.name)
            st.success(f"Uploaded **{ds['dataset_name']}** — "
                       f"{ds['metadata'].get('cleaned_rows', '?')} rows")
            meta = ds.get("metadata", {}).get("profile", {})
            st.json({"rows": meta.get("n_rows"), "cols": meta.get("n_cols"),
                     "missing": meta.get("n_missing"),
                     "duplicates": meta.get("n_duplicates"),
                     "roles": meta.get("roles")})
        except ApiError as e:
            st.error(f"Upload failed: {e.detail}")
        except requests.RequestException:
            st.error("Backend unreachable.")
    st.divider()
    st.subheader("Your datasets")
    try:
        ds_list = api.list_datasets(st.session_state["token"])
    except (ApiError, requests.RequestException):
        ds_list = []
    for d in ds_list:
        c1, c2, c3 = st.columns([4, 2, 1])
        c1.write(f"**{d['dataset_name']}** · {d['file_type']} · "
                 f"{d['upload_date'][:10] if d.get('upload_date') else ''}")
        if c2.button("Delete", key=f"del_{d['id']}"):
            try:
                api.delete_dataset(st.session_state["token"], d["id"])
                st.rerun()
            except (ApiError, requests.RequestException) as e:
                st.error(getattr(e, "detail", str(e)))


def page_explorer():
    st.header("🔍 Data Explorer")
    ds_id, ds_name = dataset_picker()
    if ds_id is None:
        return
    try:
        prev = api.dataset_preview(st.session_state["token"], ds_id)
    except (ApiError, requests.RequestException) as e:
        st.error(f"Failed: {getattr(e, 'detail', e)}")
        return
    st.caption(f"{prev['total_rows']:,} rows × {prev['total_cols']} columns")
    info = prev.get("column_info", [])
    if info:
        st.dataframe(pd.DataFrame([{
            "column": c["name"], "type": c["kind"], "missing": c["missing"],
            "unique": c["unique"], "role": c.get("role") or "-",
        } for c in info]), use_container_width=True, hide_index=True)
    rows = prev.get("rows", [])
    if rows:
        df = pd.DataFrame(rows)
        for col in df.columns:
            df[col] = df[col].astype("object")
        st.dataframe(df, use_container_width=True, height=420)
        csv = df.to_csv(index=False).encode()
        st.download_button("Download preview CSV", csv, "preview.csv", "text/csv")


def page_ai():
    st.header("🤖 AI Data Analyst")
    ds_id, ds_name = dataset_picker()
    if ds_id is None:
        return
    if "chat" not in st.session_state:
        st.session_state["chat"] = []

    suggestions = [
        "Which product generated the highest revenue?",
        "What is the monthly revenue trend?",
        "Which region has the lowest sales?",
        "Predict next month's revenue",
        "Give me top 5 business insights",
        "Which products are underperforming?",
        "Identify anomalies in the data",
    ]
    cols = st.columns(2)
    for i, s in enumerate(suggestions):
        if cols[i % 2].button(s, key=f"sug_{i}", use_container_width=True):
            st.session_state["pending_q"] = s

    for msg in st.session_state["chat"]:
        cls = "chat-user" if msg["role"] == "user" else "chat-bot"
        st.markdown(f"<div class='{cls}'><b>{'You' if msg['role']=='user' else 'Analyst'}</b><br>{msg['text']}</div>",
                    unsafe_allow_html=True)
        if msg.get("chart"):
            render_chart(msg["chart"])

    q = st.session_state.pop("pending_q", None) or st.chat_input("Ask about your data…")
    if q:
        st.session_state["chat"].append({"role": "user", "text": q})
        st.markdown(f"<div class='chat-user'><b>You</b><br>{q}</div>", unsafe_allow_html=True)
        with st.spinner("Analyzing…"):
            try:
                resp = api.ask(st.session_state["token"], q, ds_id)
            except ApiError as e:
                resp = {"answer": f"Error: {e.detail}", "chart": None}
            except requests.RequestException:
                resp = {"answer": "Backend unreachable.", "chart": None}
        badge = " ✨ LLM" if resp.get("llm_used") else " ⚙ rules"
        st.session_state["chat"].append({
            "role": "assistant",
            "text": f"{resp.get('answer','')}  \n\n*tool: `{resp.get('tool_used')}`{badge}*",
            "chart": resp.get("chart"),
        })
        st.rerun()


def page_insights():
    st.header("💡 Business Insights")
    ds_id, ds_name = dataset_picker()
    if ds_id is None:
        return
    if st.button("Generate insights", type="primary"):
        with st.spinner("Analyzing dataset…"):
            try:
                resp = api.analyze(st.session_state["token"], ds_id, "insights")
                st.session_state["insights"] = resp.get("result", {}).get("insights", [])
            except (ApiError, requests.RequestException) as e:
                st.error(getattr(e, "detail", str(e)))
    insights = st.session_state.get("insights", [])
    sev_icon = {"positive": "🟢", "negative": "🔴", "risk": "🟠", "neutral": "⚪"}
    for ins in insights:
        sev = ins.get("severity", "neutral")
        st.markdown(
            f"<div class='kpi-card' style='margin-bottom:.7rem'>"
            f"<span class='sev-{sev}'>{sev_icon.get(sev,'•')} {sev.upper()}</span>"
            f"<br><b>{ins.get('title')}</b><br>{ins.get('detail')}</div>",
            unsafe_allow_html=True)


def page_predictive():
    st.header("🔮 Predictive Analytics")
    st.caption("Statistical forecasts are estimates, not guaranteed outcomes.")
    ds_id, ds_name = dataset_picker()
    if ds_id is None:
        return
    c1, c2, c3 = st.columns(3)
    periods = c1.number_input("Periods ahead", 1, 24, 6)
    freq = c2.selectbox("Frequency", ["month", "week", "day", "quarter", "year"], index=0)
    if c3.button("Run forecast", type="primary", use_container_width=True):
        with st.spinner("Forecasting…"):
            try:
                resp = api.analyze(st.session_state["token"], ds_id, "forecast",
                                   {"periods": int(periods), "freq": freq})
                st.session_state["forecast"] = resp
            except (ApiError, requests.RequestException) as e:
                st.error(getattr(e, "detail", str(e)))
    fc = st.session_state.get("forecast")
    if fc:
        res = fc.get("result", {})
        if "error" in res:
            st.warning(res["error"])
        else:
            st.info(res.get("disclaimer", ""))
            render_chart(fc.get("chart"))
            f1, f2, f3 = st.columns(3)
            f1.metric("Direction", res.get("direction", "-"))
            f2.metric("Slope / period", f"{res.get('slope_per_period', 0):,.2f}")
            f3.metric("MAE", f"{res.get('mae', 0):,.2f}")


def page_reports():
    st.header("📄 Reports")
    ds_id, ds_name = dataset_picker()
    if ds_id is None:
        return
    name = st.text_input("Report name (optional)", placeholder="Q4 Performance Report")
    if st.button("Generate PDF report", type="primary"):
        with st.spinner("Generating PDF…"):
            try:
                rep = api.generate_report(st.session_state["token"], ds_id, name or None)
                st.success(f"Report **{rep['report_name']}** generated")
            except ApiError as e:
                st.error(f"Report failed: {e.detail}")
            except requests.RequestException:
                st.error("Backend unreachable.")
    st.divider()
    st.subheader("Generated reports")
    try:
        reports = api.list_reports(st.session_state["token"])
    except (ApiError, requests.RequestException):
        reports = []
    for r in reports:
        c1, c2 = st.columns([4, 1])
        c1.write(f"**{r['report_name']}** · dataset #{r['dataset_id']} · {str(r['created_at'])[:19]}")
        if c2.button("Download", key=f"rep_{r['id']}"):
            try:
                pdf = api.download_report(st.session_state["token"], r["id"])
                st.download_button("Save PDF", pdf, f"{r['report_name']}.pdf",
                                   "application/pdf", key=f"dl_{r['id']}")
            except ApiError as e:
                st.error(e.detail)


def page_history():
    st.header("🕘 Analysis History")
    try:
        hist = api.ai_history(st.session_state["token"])
    except (ApiError, requests.RequestException) as e:
        st.error(getattr(e, "detail", str(e)))
        return
    if not hist:
        st.info("No analyses yet — ask the AI analyst some questions.")
        return
    for h in hist:
        with st.expander(f"{str(h['created_at'])[:19]} — {h['question'][:80]}"):
            st.caption(f"dataset #{h['dataset_id']} · tool `{h.get('tool')}`"
                       f"{' · ✨ LLM' if h.get('llm_used') else ''}")
            st.write(h["question"])


def page_profile():
    st.header("👤 User Profile")
    user = st.session_state.get("user", {})
    st.json(user)
    st.caption(f"Member since {str(user.get('created_at', ''))[:10]}")


# ---------------------------------------------------------------- main
require_auth()
section = sidebar_nav()
token = st.session_state["token"]
try:
    st.session_state["user"] = api.me(token)
except ApiError:
    st.session_state.pop("token", None)
    st.session_state.pop("user", None)
    st.warning("Session expired — please sign in again.")
    st.rerun()

if section == "Logout":
    st.session_state.clear()
    st.rerun()

pages = {
    "Overview": page_overview,
    "Upload Dataset": page_upload,
    "Data Explorer": page_explorer,
    "AI Data Analyst": page_ai,
    "Business Insights": page_insights,
    "Predictive Analytics": page_predictive,
    "Reports": page_reports,
    "Analysis History": page_history,
    "User Profile": page_profile,
}
pages[section]()
