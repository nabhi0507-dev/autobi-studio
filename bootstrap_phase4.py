from pathlib import Path

FILES = {
    "frontend/requirements.txt": """streamlit==1.41.1
plotly==5.24.1
requests==2.32.3
pandas==2.2.3
""",
    "sample_data/sample_sales.csv": """Customer Email,Phone,Region,Category,Product,Revenue,Units_Sold
alice@acme.com,+1-555-0101,North,Electronics,Laptop Pro,1200,2
alice@acme.com,+1-555-0101,North,Electronics,Laptop Pro,1200,2
bob@acme.com,+1-555-0102,South,Electronics,Wireless Mouse,150,5
carol@acme.com,+1-555-0103,East,Furniture,Standing Desk,850,1
dave@acme.com,+1-555-0104,West,Furniture,Ergonomic Chair,640,2
eve@acme.com,+1-555-0105,North,Software,Cloud Suite,950,3
frank@acme.com,+1-555-0106,South,Software,Analytics Addon,480,4
grace@acme.com,+1-555-0107,East,Electronics,Monitor 4K,720,2
heidi@acme.com,+1-555-0108,West,Software,Cloud Suite,1100,4
""",
    "frontend/app.py": """import pandas as pd
import plotly.express as px
import requests
import streamlit as st

API_URL = "http://127.0.0.1:8000"

st.set_page_config(page_title="AutoBI Studio", page_icon="📊", layout="wide")


def _headers() -> dict[str, str]:
    token = st.session_state.get("token")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _render_plotly(chart_type: str, data: list[dict], x_field: str | None, y_field: str | None, title: str):
    if not data:
        st.info("Query returned 0 rows.")
        return

    df = pd.DataFrame(data)
    ct = (chart_type or "bar").lower()

    if ct == "kpi":
        val = df.iloc[0][y_field] if y_field and y_field in df.columns else df.iloc[0, 0]
        st.metric(label=title, value=f"{val:,.2f}" if isinstance(val, (int, float)) else str(val))
        return
    if ct == "table" or not x_field or x_field not in df.columns or y_field not in df.columns:
        st.dataframe(df, use_container_width=True)
        return

    if ct == "bar":
        fig = px.bar(df, x=x_field, y=y_field, title=title, template="plotly_dark")
    elif ct == "line":
        fig = px.line(df, x=x_field, y=y_field, title=title, markers=True, template="plotly_dark")
    elif ct == "pie":
        fig = px.pie(df, names=x_field, values=y_field, title=title, template="plotly_dark")
    elif ct == "scatter":
        fig = px.scatter(df, x=x_field, y=y_field, title=title, template="plotly_dark")
    else:
        fig = px.bar(df, x=x_field, y=y_field, title=title, template="plotly_dark")

    st.plotly_chart(fig, use_container_width=True)


# -------------------- AUTH GATE --------------------
if "token" not in st.session_state:
    st.title("📊 AutoBI Studio — Secure Multi-Tenant BI")
    st.caption("Zero-Touch Data Cleaning • Per-Tenant DuckDB Isolation • Schema-Only AI Agents")

    tab_login, tab_reg = st.tabs(["Login", "Register New Company Workspace"])

    with tab_login:
        with st.form("login_form"):
            email = st.text_input("Email", placeholder="owner@company.com")
            password = st.text_input("Password", type="password")
            auto_wipe = st.checkbox("Auto-Wipe Workspace on Logout (Zero-Retention Mode)", value=False)
            submitted = st.form_submit_button("Sign In", type="primary")
            if submitted:
                res = requests.post(
                    f"{API_URL}/auth/login",
                    json={"email": email, "password": password, "auto_wipe_on_logout": auto_wipe},
                    timeout=15,
                )
                if res.status_code == 200:
                    body = res.json()
                    st.session_state["token"] = body["access_token"]
                    st.session_state["tenant_id"] = body["tenant_id"]
                    st.session_state["role"] = body["role"]
                    st.session_state["email"] = email
                    st.session_state["pinned_widgets"] = []
                    st.rerun()
                else:
                    st.error(res.json().get("detail", "Login failed."))

    with tab_reg:
        with st.form("register_form"):
            r_email = st.text_input("Owner Email", placeholder="owner@company.com")
            r_tenant = st.text_input("Company Workspace ID", placeholder="acme_corp")
            r_pass = st.text_input("Password", type="password")
            r_sub = st.form_submit_button("Create Isolated Workspace")
            if r_sub:
                res = requests.post(
                    f"{API_URL}/auth/register",
                    json={"email": r_email, "password": r_pass, "tenant_id": r_tenant},
                    timeout=15,
                )
                if res.status_code == 200:
                    st.success("Workspace created! Switch to the Login tab to sign in.")
                else:
                    st.error(res.json().get("detail", "Registration failed."))
    st.stop()


# -------------------- SIDEBAR --------------------
with st.sidebar:
    st.header("🔐 Workspace Session")
    st.markdown(f"**Tenant:** `{st.session_state['tenant_id']}`")
    st.markdown(f"**User:** `{st.session_state['email']}`")
    st.markdown(f"**Role:** `{st.session_state['role'].upper()}`")
    st.divider()

    if st.button("🚪 Logout", use_container_width=True):
        res = requests.post(f"{API_URL}/auth/logout", headers=_headers(), timeout=15)
        wiped = res.json().get("workspace_auto_wiped", False) if res.status_code == 200 else False
        st.session_state.clear()
        if wiped:
            st.toast("Workspace auto-wiped on logout.")
        st.rerun()

    if st.session_state["role"] == "owner":
        if st.button("💣 Nuke Workspace Data", type="secondary", use_container_width=True):
            res = requests.delete(f"{API_URL}/workspace/nuke", headers=_headers(), timeout=15)
            if res.status_code == 200:
                st.session_state["pinned_widgets"] = []
                st.warning("All tenant DuckDB files permanently deleted.")
            else:
                st.error(res.text)


# -------------------- MAIN STUDIO --------------------
st.title("📊 AutoBI Studio")
t_upload, t_pbi, t_ai, t_audit = st.tabs(
    ["1. Upload & Cleaning Audit", "2. Power BI Visual Builder", "3. AI Prompt-to-Dashboard", "4. Security & Audit Trail"]
)

# TAB 1: UPLOAD & CLEANING AUDIT
with t_upload:
    st.subheader("Zero-Touch Ingestion, PII Shield & 100% Reconciliation")
    uploaded = st.file_uploader("Upload raw CSV dataset", type=["csv"])
    if uploaded and st.button("Run Autonomous Cleaning Pipeline", type="primary"):
        res = requests.post(
            f"{API_URL}/data/upload",
            headers=_headers(),
            files={"file": (uploaded.name, uploaded.getvalue(), "text/csv")},
            timeout=30,
        )
        if res.status_code == 200:
            out = res.json()
            st.success(f"Reconciliation Status: {out['reconciliation']['status']}")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Raw Rows", out["reconciliation"]["raw_rows"])
            c2.metric("Clean Rows", out["reconciliation"]["clean_rows"])
            c3.metric("Exact Dupes Removed", out["reconciliation"]["exact_dupes_removed"])
            c4.metric("Quarantined Rows", out["reconciliation"]["quarantined_rows"])

            st.info(f"**PII Columns Automatically Hashed:** {out['pii_masked_columns'] or 'None detected'}")
            st.json(out["schema_metadata"])
        else:
            st.error(res.json().get("detail", res.text))

# TAB 2: POWER BI VISUAL BUILDER
with t_pbi:
    st.subheader("No-Code Power BI Canvas")
    schema_res = requests.get(f"{API_URL}/dashboard/schema", headers=_headers(), timeout=15)
    if schema_res.status_code != 200:
        st.info("Upload a CSV in Tab 1 to unlock the Visual Builder.")
    else:
        cols = [c["name"] for c in schema_res.json()["columns"]]
        c1, c2, c3, c4 = st.columns(4)
        chart_type = c1.selectbox("Visual Type", ["bar", "line", "pie", "scatter", "kpi", "table"])
        x_col = c2.selectbox("X-Axis (Dimension)", [None] + cols)
        y_col = c3.selectbox("Y-Axis (Measure)", cols, index=len(cols) - 1)
        agg = c4.selectbox("Aggregation", ["SUM", "AVG", "COUNT", "MIN", "MAX"])

        if st.button("Build Visual", type="primary"):
            vis_res = requests.post(
                f"{API_URL}/dashboard/build-visual",
                headers=_headers(),
                json={"chart_type": chart_type, "x_col": x_col, "y_col": y_col, "aggregation": agg},
                timeout=20,
            )
            if vis_res.status_code == 200:
                st.session_state["last_visual"] = vis_res.json()
            else:
                st.error(vis_res.json().get("detail", vis_res.text))

        if "last_visual" in st.session_state:
            lv = st.session_state["last_visual"]
            spec = lv["plotly_spec"]
            _render_plotly(lv["chart_type"], lv["data"], spec["x_field"], spec["y_field"], spec["title"])
            with st.expander("View sqlglot-Verified SQL"):
                st.code(lv["sql"], language="sql")
            if st.button("📌 Pin Visual to Dashboard"):
                st.session_state.setdefault("pinned_widgets", []).append(lv)
                st.success("Pinned to your dashboard canvas below!")

        if st.session_state.get("pinned_widgets"):
            st.divider()
            st.markdown("### 📌 Pinned Dashboard Canvas")
            dash_title = st.text_input("Dashboard Title", value="Executive Overview")
            if st.button("💾 Save Dashboard to Isolated Tenant DB"):
                save_res = requests.post(
                    f"{API_URL}/dashboard/save",
                    headers=_headers(),
                    json={
                        "page_name": "Main",
                        "title": dash_title,
                        "widgets": st.session_state["pinned_widgets"],
                    },
                    timeout=15,
                )
                if save_res.status_code == 200:
                    st.success(f"Saved! Dashboard ID: `{save_res.json()['dashboard_id']}`")
                else:
                    st.error(save_res.json().get("detail", save_res.text))

            grid_cols = st.columns(2)
            for idx, widget in enumerate(st.session_state["pinned_widgets"]):
                with grid_cols[idx % 2]:
                    spec = widget["plotly_spec"]
                    _render_plotly(widget["chart_type"], widget["data"], spec["x_field"], spec["y_field"], spec["title"])

# TAB 3: AI PROMPT-TO-DASHBOARD
with t_ai:
    st.subheader("Schema-Only LangGraph + Gemini BI Agent")
    st.caption("Zero raw rows are sent to Gemini—only column names, data types, and summary stats.")
    prompt = st.text_input("Ask a business question", placeholder="Show total revenue by region as a bar chart")
    if st.button("Generate with AI", type="primary") and prompt:
        with st.spinner("Agent planning SQL, validating AST, and querying isolated DuckDB..."):
            res = requests.post(
                f"{API_URL}/dashboard/prompt",
                headers=_headers(),
                json={"prompt": prompt},
                timeout=45,
            )
        if res.status_code == 200:
            ai_out = res.json()
            spec = ai_out["plotly_spec"]
            st.success(ai_out.get("executive_summary", "Visual generated."))
            _render_plotly(spec.get("type", "bar"), ai_out["data"], spec.get("x_field"), spec.get("y_field"), spec.get("title", "AI Visual"))
            with st.expander("View sqlglot-Verified SQL"):
                st.code(ai_out["sql"], language="sql")
        else:
            st.error(res.json().get("detail", res.text))

# TAB 4: SECURITY & AUDIT TRAIL
with t_audit:
    st.subheader("Append-Only Tenant Audit Trail (Owner Only)")
    if st.button("Refresh Audit Logs"):
        res = requests.get(f"{API_URL}/audit/logs", headers=_headers(), timeout=15)
        if res.status_code == 200:
            logs = res.json()["logs"]
            st.dataframe(pd.DataFrame(logs), use_container_width=True)
        else:
            st.error(res.json().get("detail", res.text))
""",
}

for rel_path, content in FILES.items():
    path = Path(rel_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")

print("Phase 4 frontend & sample data created successfully!")