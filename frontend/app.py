import os
import pandas as pd
import plotly.express as px
import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="AutoBI Studio", page_icon="📊", layout="wide")


def _err_msg(res: requests.Response) -> str:
    try:
        data = res.json()
        return str(data.get("detail", data))
    except Exception:
        return res.text or f"HTTP {res.status_code}"



import base64 as _b64
import json as _json
import time as _time


def _restore_session_from_url():
    if st.session_state.get("token"):
        return
    token = st.query_params.get("session")
    if not token:
        return
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = _json.loads(_b64.urlsafe_b64decode(padded).decode("utf-8"))
        if payload.get("exp") and float(payload["exp"]) < _time.time():
            st.query_params.clear()
            return
        st.session_state["token"] = token
                    st.query_params["session"] = token
        st.session_state["email"] = payload.get("sub") or payload.get("email", "")
        st.session_state["tenant_id"] = payload.get("tenant_id", "")
        st.session_state["role"] = payload.get("role", "viewer")
        st.session_state["account_type"] = payload.get("account_type", "organization")
    except Exception:
        st.query_params.clear()


_restore_session_from_url()


def _get_cached_schema(force_refresh: bool = False) -> tuple[int, dict]:
    if force_refresh or "cached_schema" not in st.session_state:
        _sc, _sj = _get_cached_schema()
        class _CachedSchemaResp:
            status_code = _sc
            def json(self): return _sj
        r = _CachedSchemaResp()
        st.session_state["cached_schema"] = (r.status_code, r.json() if r.status_code == 200 else {})
    return st.session_state["cached_schema"]


def _headers() -> dict[str, str]:
    token = st.session_state.get("token")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _build_plotly_fig(chart_type: str, df: pd.DataFrame, x_field: str | None, y_field: str | None, title: str):
    ct = (chart_type or "bar").lower()
    if ct == "bar":
        return px.bar(df, x=x_field, y=y_field, title=title, template="plotly_dark")
    if ct == "line":
        return px.line(df, x=x_field, y=y_field, title=title, markers=True, template="plotly_dark")
    if ct == "pie":
        return px.pie(df, names=x_field, values=y_field, title=title, template="plotly_dark")
    if ct == "scatter":
        return px.scatter(df, x=x_field, y=y_field, title=title, template="plotly_dark")
    return px.bar(df, x=x_field, y=y_field, title=title, template="plotly_dark")


def _export_dashboard_html(title: str, widgets: list[dict]) -> str:
    import html as _html

    sections: list[str] = []
    for idx, w in enumerate(widgets):
        spec = w.get("plotly_spec", {})
        w_title = _html.escape(str(spec.get("title", f"Visual {idx + 1}")))
        ct = (w.get("chart_type") or "bar").lower()
        data = w.get("data") or []
        sql_txt = _html.escape(str(w.get("sql", "")))

        if not data:
            body_html = "<p>No data returned.</p>"
        else:
            df = pd.DataFrame(data)
            x_f, y_f = spec.get("x_field"), spec.get("y_field")
            if ct == "kpi":
                val = df.iloc[0][y_f] if y_f and y_f in df.columns else df.iloc[0, 0]
                formatted = f"{val:,.2f}" if isinstance(val, (int, float)) else _html.escape(str(val))
                body_html = f"<div class='kpi'>{formatted}</div>"
            elif ct == "table" or not x_f or x_f not in df.columns or y_f not in df.columns:
                body_html = df.to_html(index=False, classes="tbl")
            else:
                fig = _build_plotly_fig(ct, df, x_f, y_f, spec.get("title", ""))
                body_html = fig.to_html(full_html=False, include_plotlyjs=("cdn" if idx == 0 else False))

        sql_block = f"<details><summary>Verified SQL</summary><pre>{sql_txt}</pre></details>" if sql_txt else ""
        sections.append(f"<div class='card'><h3>{w_title}</h3>{body_html}{sql_block}</div>")

    safe_title = _html.escape(title or "AutoBI Executive Report")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{safe_title}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; background: #0e1117; color: #fafafa; margin: 24px; }}
  h1 {{ margin-bottom: 4px; }}
  .sub {{ color: #9aa0a6; margin-bottom: 24px; font-size: 14px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 20px; }}
  .card {{ background: #161b22; border: 1px solid #30363d; border-radius: 10px; padding: 16px; }}
  .kpi {{ font-size: 36px; font-weight: 700; color: #58a6ff; padding: 16px 0; }}
  .tbl {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  .tbl th, .tbl td {{ border: 1px solid #30363d; padding: 6px 8px; text-align: left; }}
  details {{ margin-top: 10px; font-size: 12px; color: #8b949e; }}
  pre {{ background: #0d1117; padding: 10px; border-radius: 6px; overflow-x: auto; color: #c9d1d9; }}
</style>
</head>
<body>
  <h1>{safe_title}</h1>
  <div class="sub">Generated by AutoBI Studio &bull; Print to PDF from your browser (Ctrl+P)</div>
  <div class="grid">{"".join(sections)}</div>
</body>
</html>"""


def _render_plotly(chart_type: str, data: list[dict], x_field: str | None, y_field: str | None, title: str, key: str = "chart"):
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

    st.plotly_chart(fig, use_container_width=True, key=key)


# -------------------- AUTH GATE --------------------
if "token" not in st.session_state:
    st.title("📊 AutoBI Studio — Secure Multi-Tenant BI")
    st.caption("Zero-Touch Data Cleaning • Per-Tenant DuckDB Isolation • Schema-Only AI Agents")

    tab_login, tab_reg, tab_reset = st.tabs(["Login", "Register Account", "Forgot Password"])

    with tab_login:
        with st.form("login_form"):
            email = st.text_input("Email", placeholder="you@example.com")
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
                    st.session_state["account_type"] = body.get("account_type", "organization")
                    st.session_state["full_name"] = body.get("full_name", "")
                    st.session_state["email"] = email
                    st.session_state["pinned_widgets"] = []
                    st.rerun()
                else:
                    st.error(_err_msg(res))

    with tab_reset:
        st.subheader("Reset Your Password")
        with st.form("forgot_password_form"):
            fp_email = st.text_input("Registered Email", placeholder="you@example.com")
            fp_sub = st.form_submit_button("Generate Reset Token", type="primary")
            if fp_sub:
                res = requests.post(
                    f"{API_URL}/auth/forgot-password",
                    json={"email": fp_email},
                    timeout=15,
                )
                if res.status_code == 200:
                    data = res.json()
                    st.success(data.get("message", "Reset token generated."))
                    if data.get("demo_reset_token"):
                        st.info("Demo Mode (no SMTP configured) — copy your 15-minute reset token below:")
                        st.code(data["demo_reset_token"], language="text")
                else:
                    st.error(_err_msg(res))

        st.divider()
        with st.form("reset_password_form"):
            rp_email = st.text_input("Email", placeholder="you@example.com", key="rp_email")
            rp_token = st.text_input("Reset Token", placeholder="Paste your reset token")
            rp_new_pass = st.text_input("New Password", type="password")
            rp_sub = st.form_submit_button("Update Password", type="primary")
            if rp_sub:
                res = requests.post(
                    f"{API_URL}/auth/reset-password",
                    json={"email": rp_email, "reset_token": rp_token, "new_password": rp_new_pass},
                    timeout=15,
                )
                if res.status_code == 200:
                    st.success(res.json().get("message", "Password updated!"))
                else:
                    st.error(_err_msg(res))

    with tab_reg:
        acct_choice = st.radio(
            "Choose Account Type",
            ["Individual (Personal Sandbox)", "Organization (Team Workspace)"],
            horizontal=True,
        )
        is_individual = acct_choice.startswith("Individual")

        with st.form("register_form"):
            if is_individual:
                r_name = st.text_input("Full Name", placeholder="Abhishek Soni")
                r_email = st.text_input("Email", placeholder="you@gmail.com")
                r_pass = st.text_input("Password", type="password")
                r_tenant = None
                btn_label = "Create Personal Account"
            else:
                r_name = ""
                r_email = st.text_input("Owner Email", placeholder="owner@company.com")
                r_tenant = st.text_input("Company Workspace ID", placeholder="acme_corp")
                r_pass = st.text_input("Password", type="password")
                btn_label = "Create Organization Workspace"

            r_sub = st.form_submit_button(btn_label, type="primary")
            if r_sub:
                payload = {
                    "email": r_email,
                    "password": r_pass,
                    "account_type": "individual" if is_individual else "organization",
                    "full_name": r_name,
                }
                if not is_individual:
                    payload["tenant_id"] = r_tenant

                res = requests.post(
                    f"{API_URL}/auth/register",
                    json=payload,
                    timeout=15,
                )
                if res.status_code == 200:
                    data = res.json()
                    if is_individual:
                        st.success(f"Personal sandbox created (`{data['tenant_id']}`)! Switch to the Login tab to sign in.")
                    else:
                        st.success(f"Organization workspace `{data['tenant_id']}` created! Switch to the Login tab to sign in.")
                else:
                    st.error(_err_msg(res))
    st.stop()


# -------------------- SIDEBAR --------------------
with st.sidebar:
    st.header("🔐 Workspace Session")
    st.markdown(f"**Tenant:** `{st.session_state['tenant_id']}`")
    st.markdown(f"**User:** `{st.session_state['email']}`")
    st.markdown(f"**Role:** `{st.session_state['role'].upper()}`")
    acct_label = "Personal Sandbox" if st.session_state.get("account_type") == "individual" else "Organization"
    st.markdown(f"**Account:** `{acct_label}`")
    st.divider()

    if st.button("🚪 Logout", use_container_width=True):
        res = requests.post(f"{API_URL}/auth/logout", headers=_headers(), timeout=15)
        wiped = res.json().get("workspace_auto_wiped", False) if res.status_code == 200 else False
        st.session_state.clear()
        st.query_params.clear()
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
_user_role = st.session_state.get("role", "viewer")

# VIEWER_READ_ONLY_GUARD
if _user_role == "viewer":
    st.info("You are signed in with **VIEWER** (read-only) access. You can inspect saved dashboards below.")
    load_res = requests.get(f"{API_URL}/dashboard/load", headers=_headers(), timeout=15)
    if load_res.status_code == 200:
        dashboards = load_res.json().get("dashboards", [])
        if not dashboards:
            st.warning("No dashboards have been saved to this workspace yet.")
        for d in dashboards:
            st.subheader(f"{d.get('title', 'Dashboard')} ({d.get('page_name', 'Main')})")
            grid_cols = st.columns(2)
            for idx, w in enumerate(d.get("widgets", [])):
                with grid_cols[idx % 2]:
                    spec = w["plotly_spec"]
                    _render_plotly(w["chart_type"], w["data"], spec["x_field"], spec["y_field"], spec["title"], key=f"viewer_{d.get('dashboard_id')}_{idx}")
    else:
        st.error(_err_msg(load_res))
    st.stop()

t_upload, t_pbi, t_ai, t_audit = st.tabs(
    ["1. Upload & Cleaning Audit", "2. Power BI Visual Builder", "3. AI Prompt-to-Dashboard", "4. Security & Audit Trail"]
)

# TAB 1: UPLOAD & CLEANING AUDIT
with t_upload:
    st.subheader("Zero-Touch Ingestion, PII Shield & 100% Reconciliation")
    if st.button("Load Sample Workspace (Customers + Orders)", type="secondary"):
        s_res = requests.post(f"{API_URL}/data/load-sample", headers=_headers(), timeout=30)
        if s_res.status_code == 200:
            st.session_state.pop("cached_schema", None)
            st.success(s_res.json().get("message", "Sample workspace loaded!"))
            st.info("Switch to Tab 2 (Visual Builder) or Tab 3 (AI Prompt-to-Dashboard) to explore immediately.")
        else:
            st.error(_err_msg(s_res))
    st.divider()
    if "uploader_key" not in st.session_state:
        st.session_state["uploader_key"] = 0
    up_col, clr_col = st.columns([5, 1])
    with up_col:
        uploaded = st.file_uploader(
            "Drag and drop or browse a CSV / Excel file (.csv, .xlsx, .xls)",
            type=["csv", "xlsx", "xls"],
            key=f"file_uploader_{st.session_state['uploader_key']}",
        )
    with clr_col:
        st.write("")
        st.write("")
        if st.button("Clear File", use_container_width=True):
            st.session_state["uploader_key"] += 1
            st.session_state.pop("cached_schema", None)
            st.rerun()
    custom_table = st.text_input("Table Name (optional — defaults to filename)", placeholder="e.g. sales, customers, orders")
    if uploaded and st.button("Run Autonomous Cleaning Pipeline", type="primary"):
        form_data = {"table_name": custom_table.strip()} if custom_table.strip() else {}
        res = requests.post(
            f"{API_URL}/data/upload",
            headers=_headers(),
            files={"file": (uploaded.name, uploaded.getvalue(), "application/octet-stream")},
            data=form_data,
            timeout=30,
        )
        if res.status_code == 200:
            out = res.json()
            tables_list = out.get("tables_ingested", [])
            if len(tables_list) > 1:
                st.success(f"Ingested {len(tables_list)} Excel sheets: {', '.join(t['table_name'] for t in tables_list)}")
            else:
                tables_list = out.get("tables_ingested", [])
            if len(tables_list) > 1:
                st.success(f"Ingested {len(tables_list)} Excel sheets: {', '.join(t['table_name'] for t in tables_list)}")
            else:
                st.success(f"Reconciliation Status: {out['reconciliation']['status']}")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Raw Rows", out["reconciliation"]["raw_rows"])
            c2.metric("Clean Rows", out["reconciliation"]["clean_rows"])
            c3.metric("Exact Dupes Removed", out["reconciliation"]["exact_dupes_removed"])
            c4.metric("Quarantined Rows", out["reconciliation"]["quarantined_rows"])

            st.info(f"**PII Columns Automatically Hashed:** {out['pii_masked_columns'] or 'None detected'}")
            st.session_state.pop("cached_schema", None)
            st.json(out["schema_metadata"])
        else:
            st.error(_err_msg(res))

# TAB 2: POWER BI VISUAL BUILDER
with t_pbi:
    st.subheader("No-Code Power BI Canvas")
    if "cached_schema" not in st.session_state:
        _sc, _sj = _get_cached_schema()
        class _CachedSchemaResp:
            status_code = _sc
            def json(self): return _sj
        _sr = _CachedSchemaResp()
        st.session_state["cached_schema"] = (_sr.status_code, _sr.json() if _sr.status_code == 200 else {})
    _sc_code, _sc_json = st.session_state["cached_schema"]
    class _CachedRes:
        status_code = _sc_code
        def json(self): return _sc_json
    schema_res = _CachedRes()
    if schema_res.status_code != 200:
        st.info("Upload a CSV in Tab 1 to unlock the Visual Builder.")
    else:
        schema_data = schema_res.json()
        tables_dict = schema_data.get("tables", {})
        available_tables = sorted(tables_dict.keys()) or ["clean_data"]
        selected_table = st.selectbox("Active Dataset Table", available_tables, index=0, key="pbi_active_table")
        col_metas = tables_dict.get(selected_table, schema_data).get("columns", [])
        cols = [c["name"] for c in col_metas]

        def _is_numeric(meta: dict) -> bool:
            t = str(meta.get("dtype") or meta.get("type") or "").lower()
            return any(k in t for k in ("int", "float", "double", "decimal", "numeric", "real"))

        numeric_cols = [c["name"] for c in col_metas if _is_numeric(c)] or cols
        cat_cols = [c["name"] for c in col_metas if not _is_numeric(c)][:3]

        # ---- GLOBAL SLICERS & EXECUTIVE KPI STRIP ----
        active_filters: dict[str, list] = {}
        if cat_cols:
            with st.expander("Global Dashboard Slicers (Filters All KPIs & Pinned Charts)", expanded=True):
                slicer_cols = st.columns(len(cat_cols))
                for i, c_name in enumerate(cat_cols):
                    cache_key = f"slicer_opts_{st.session_state['tenant_id']}_{selected_table}_{c_name}"
                    if cache_key not in st.session_state:
                        opt_res = requests.post(
                            f"{API_URL}/dashboard/build-visual",
                            headers=_headers(),
                            json={
                                "chart_type": "table",
                                "x_col": c_name,
                                "y_col": c_name,
                                "aggregation": "COUNT",
                                "limit": 50,
                                "table_name": selected_table,
                            },
                            timeout=15,
                        )
                        if opt_res.status_code == 200:
                            rows = opt_res.json().get("data", [])
                            vals = sorted({str(r.get("x_value")) for r in rows if r.get("x_value") is not None})
                            st.session_state[cache_key] = vals
                        else:
                            st.session_state[cache_key] = []

                    selected = slicer_cols[i].multiselect(
                        f"Filter: {c_name}",
                        options=st.session_state[cache_key],
                        key=f"slicer_sel_{c_name}",
                    )
                    if selected:
                        active_filters[c_name] = selected

        # Executive KPI Strip
        kpi_measure = st.selectbox("Primary KPI Measure", numeric_cols, index=len(numeric_cols) - 1, key="kpi_measure_sel")
        k1, k2, k3, k4 = st.columns(4)

        def _fetch_kpi(y_col_name: str, agg_fn: str):
            r = requests.post(
                f"{API_URL}/dashboard/build-visual",
                headers=_headers(),
                json={
                    "chart_type": "kpi",
                    "x_col": None,
                    "y_col": y_col_name,
                    "aggregation": agg_fn,
                    "filters": active_filters or None,
                    "limit": 1,
                    "table_name": selected_table,
                },
                timeout=15,
            )
            if r.status_code == 200 and r.json().get("data"):
                row = r.json()["data"][0]
                return row.get("y_value", next(iter(row.values())))
            return None

        total_rows = _fetch_kpi(cols[0], "COUNT")
        sum_val = _fetch_kpi(kpi_measure, "SUM")
        avg_val = _fetch_kpi(kpi_measure, "AVG")

        k1.metric("Filtered Records", f"{int(total_rows):,}" if isinstance(total_rows, (int, float)) else "—")
        k2.metric(f"Total {kpi_measure}", f"{sum_val:,.2f}" if isinstance(sum_val, (int, float)) else "—")
        k3.metric(f"Avg {kpi_measure}", f"{avg_val:,.2f}" if isinstance(avg_val, (int, float)) else "—")
        k4.metric("Pinned Visuals", len(st.session_state.get("pinned_widgets", [])))

        st.divider()

        # ---- MANUAL VISUAL BUILDER ----
        numeric_col_set = {c["name"] for c in col_metas if _is_numeric(c)}
        c1, c2, c3, c4 = st.columns(4)
        chart_type = c1.selectbox("Visual Type", ["bar", "line", "pie", "scatter", "kpi", "table"])
        x_col = c2.selectbox("X-Axis (Dimension)", [None] + cols)
        y_col = c3.selectbox("Y-Axis (Measure)", cols, index=len(cols) - 1)
        agg_options = ["SUM", "AVG", "COUNT", "MIN", "MAX"] if y_col in numeric_col_set else ["COUNT"]
        agg = c4.selectbox("Aggregation", agg_options)
        if y_col not in numeric_col_set:
            st.caption(f"Smart Guardrail: `{y_col}` is a text column, so Aggregation is locked to `COUNT`.")

        if st.button("Build Visual", type="primary"):
            vis_res = requests.post(
                f"{API_URL}/dashboard/build-visual",
                headers=_headers(),
                json={
                    "chart_type": chart_type,
                    "x_col": x_col,
                    "y_col": y_col,
                    "aggregation": agg,
                    "filters": active_filters or None,
                    "table_name": selected_table,
                },
                timeout=20,
            )
            if vis_res.status_code == 200:
                vis_payload = vis_res.json()
                vis_payload["config"] = {
                    "chart_type": chart_type,
                    "x_col": x_col,
                    "y_col": y_col,
                    "aggregation": agg,
                    "table_name": selected_table,
                }
                st.session_state["last_visual"] = vis_payload
            else:
                st.error(_err_msg(vis_res))

        if "last_visual" in st.session_state:
            lv = st.session_state["last_visual"]
            spec = lv["plotly_spec"]
            _render_plotly(lv["chart_type"], lv["data"], spec["x_field"], spec["y_field"], spec["title"], key="preview_chart")
            with st.expander("View sqlglot-Verified SQL"):
                st.code(lv["sql"], language="sql")
            _ex1, _ex2 = st.columns(2)
            _lv_csv = pd.DataFrame(lv.get("data", [])).to_csv(index=False).encode("utf-8")
            _ex1.download_button("Download Chart Data (CSV)", data=_lv_csv, file_name="visual_data.csv", mime="text/csv", use_container_width=True)
            _ex2.download_button("Download Verified SQL", data=lv.get("sql", "").encode("utf-8"), file_name="visual_query.sql", mime="text/plain", use_container_width=True)
            if st.button("📌 Pin Visual to Dashboard"):
                st.session_state.setdefault("pinned_widgets", []).append(lv)
                st.success("Pinned to your dashboard canvas below!")
                st.rerun()

        # ---- PINNED DASHBOARD CANVAS ----
        if st.session_state.get("pinned_widgets"):
            st.divider()
            st.markdown("### 📌 Pinned Dashboard Canvas")
            if active_filters:
                st.caption(f"Active Global Filters: `{active_filters}`")

            dash_title = st.text_input("Dashboard Title", value="Executive Overview")
            _html_report = _export_dashboard_html(dash_title, st.session_state["pinned_widgets"]).encode("utf-8")
            b1, b2, b3 = st.columns([2, 2, 1])
            b3.download_button(
                "Export HTML Report",
                data=_html_report,
                file_name=f"{dash_title.strip().lower().replace(' ', '_') or 'autobi_report'}.html",
                mime="text/html",
                use_container_width=True,
            )
            if b1.button("💾 Save Dashboard to Isolated Tenant DB"):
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
                    st.error(_err_msg(save_res))

            if b2.button("🗑️ Clear Canvas"):
                st.session_state["pinned_widgets"] = []
                st.rerun()

            grid_cols = st.columns(2)
            for idx, widget in enumerate(st.session_state["pinned_widgets"]):
                with grid_cols[idx % 2]:
                    # Re-query dynamically if global slicers are active and widget has config
                    display_widget = widget
                    if active_filters and widget.get("config"):
                        cfg = widget["config"]
                        filt_res = requests.post(
                            f"{API_URL}/dashboard/build-visual",
                            headers=_headers(),
                            json={
                                "chart_type": cfg["chart_type"],
                                "x_col": cfg["x_col"],
                                "y_col": cfg["y_col"],
                                "aggregation": cfg["aggregation"],
                                "filters": active_filters,
                                "table_name": cfg.get("table_name", "clean_data"),
                            },
                            timeout=15,
                        )
                        if filt_res.status_code == 200:
                            display_widget = filt_res.json()

                    spec = display_widget["plotly_spec"]
                    _render_plotly(
                        display_widget["chart_type"],
                        display_widget["data"],
                        spec["x_field"],
                        spec["y_field"],
                        spec["title"],
                        key=f"pinned_chart_{idx}",
                    )

# TAB 3: AI PROMPT-TO-DASHBOARD
with t_ai:
    st.subheader("Schema-Only LangGraph + Gemini BI Agent")
    st.caption("Zero raw rows are sent to Gemini—only column names, data types, and summary stats. Supports cross-table JOINs.")
    if "cached_schema" not in st.session_state:
        _sc, _sj = _get_cached_schema()
        class _CachedSchemaResp:
            status_code = _sc
            def json(self): return _sj
        _sr2 = _CachedSchemaResp()
        st.session_state["cached_schema"] = (_sr2.status_code, _sr2.json() if _sr2.status_code == 200 else {})
    _asc_code, _asc_json = st.session_state["cached_schema"]
    class _CachedAIRes:
        status_code = _asc_code
        def json(self): return _asc_json
    _ai_schema_res = _CachedAIRes()
    if _ai_schema_res.status_code == 200:
        _ai_schema = _ai_schema_res.json()
        _t_names = [t for t in _ai_schema.get("tables", {}).keys() if t != "clean_data"] or ["clean_data"]
        st.markdown(f"**Available Tables:** `{'`, `'.join(_t_names)}`")
        _rels = _ai_schema.get("relationships", [])
        if _rels:
            _rel_str = " | ".join(r["suggested_join"] for r in _rels)
            st.info(f"**Auto-Detected JOIN Relationships:** `{_rel_str}`")
    _starter_prompts: list[str] = []
    if _ai_schema_res.status_code == 200:
        _primary_tbl = _t_names[0]
        _tbl_cols = _ai_schema.get("tables", {}).get(_primary_tbl, _ai_schema).get("columns", [])
        _num_c = next(
            (c["name"] for c in _tbl_cols if any(k in str(c.get("dtype") or c.get("type") or "").lower() for k in ("int", "float", "double", "decimal", "numeric", "real"))),
            None,
        )
        _cat_c = next(
            (c["name"] for c in _tbl_cols if not any(k in str(c.get("dtype") or c.get("type") or "").lower() for k in ("int", "float", "double", "decimal", "numeric", "real"))),
            None,
        )
        if _cat_c and _num_c:
            _starter_prompts.append(f"Show total {_num_c} by {_cat_c} in {_primary_tbl} as a bar chart")
        if _cat_c:
            _starter_prompts.append(f"Top 10 {_cat_c} by record count in {_primary_tbl} as a pie chart")
        if _num_c:
            _starter_prompts.append(f"What is the average {_num_c} in {_primary_tbl}?")
        if _rels:
            _starter_prompts.append(f"Join tables using {_rels[0]['suggested_join']} and show top 10 results as a bar chart")

    if _starter_prompts:
        st.caption("Quick Starter Prompts (click to run):")
        _sp_cols = st.columns(len(_starter_prompts))
        for _i, _sp in enumerate(_starter_prompts):
            if _sp_cols[_i].button(_sp, key=f"starter_prompt_{_i}", use_container_width=True):
                st.session_state["ai_prompt_input"] = _sp
                st.session_state["run_ai_prompt"] = True

    prompt = st.text_input("Ask a business question", key="ai_prompt_input", placeholder="Show total revenue by region as a bar chart")
    _trigger_ai = st.button("Generate with AI", type="primary") or st.session_state.pop("run_ai_prompt", False)
    if _trigger_ai and prompt:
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
            _render_plotly(spec.get("type", "bar"), ai_out["data"], spec.get("x_field"), spec.get("y_field"), spec.get("title", "AI Visual"), key="ai_chart")
            with st.expander("View sqlglot-Verified SQL"):
                st.code(ai_out["sql"], language="sql")
            _aex1, _aex2 = st.columns(2)
            _ai_csv = pd.DataFrame(ai_out.get("data", [])).to_csv(index=False).encode("utf-8")
            _aex1.download_button("Download AI Data (CSV)", data=_ai_csv, file_name="ai_query_data.csv", mime="text/csv", use_container_width=True)
            _aex2.download_button("Download AI SQL", data=ai_out.get("sql", "").encode("utf-8"), file_name="ai_query.sql", mime="text/plain", use_container_width=True)
        else:
            st.error(_err_msg(res))

# TAB 4: SECURITY & AUDIT TRAIL
with t_audit:
    if _user_role != "owner":
        st.warning("Security audit logs and team management are restricted to workspace OWNERS.")
    else:
        if st.session_state.get("account_type", "organization") == "organization":
            st.subheader("Team Access Management (RBAC)")
            with st.form("invite_member_form"):
                ic1, ic2, ic3 = st.columns(3)
                inv_email = ic1.text_input("Teammate Email", placeholder="analyst@company.com")
                inv_pass = ic2.text_input("Temporary Password", type="password")
                inv_role = ic3.selectbox("Role", ["analyst", "viewer"])
                if st.form_submit_button("Invite Member", type="primary"):
                    inv_res = requests.post(
                        f"{API_URL}/auth/invite",
                        headers=_headers(),
                        json={"email": inv_email, "password": inv_pass, "role": inv_role},
                        timeout=15,
                    )
                    if inv_res.status_code == 200:
                        st.success(f"Invited `{inv_email}` as `{inv_role.upper()}`.")
                    else:
                        st.error(_err_msg(inv_res))
            st.divider()

        st.subheader("Append-Only Tenant Audit Trail (Owner Only)")
        if st.button("Refresh Audit Logs"):
            res = requests.get(f"{API_URL}/audit/logs", headers=_headers(), timeout=15)
            if res.status_code == 200:
                logs = res.json()["logs"]
                st.dataframe(pd.DataFrame(logs), use_container_width=True)
            else:
                st.error(_err_msg(res))
