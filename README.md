# 📊 AutoBI Studio

![AutoBI Studio CI](https://github.com/nabhi0507-dev/autobi-studio/actions/workflows/ci.yml/badge.svg)
![Python 3.11](https://img.shields.io/badge/Python-3.11-blue?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-Per--Tenant%20Isolation-FFF000?logo=duckdb&logoColor=black)
![Streamlit](https://img.shields.io/badge/Streamlit-Live%20Demo-FF4B4B?logo=streamlit&logoColor=white)

**AutoBI Studio** is a production-grade, security-first, multi-tenant SaaS Business Intelligence platform. It combines zero-touch data cleaning, physical per-tenant DuckDB isolation, Power BI-style interactive visuals, and a schema-only AI SQL agent capable of cross-table `JOIN` analytics—without ever exposing raw customer rows to an LLM.

🚀 **Live App:** [Launch AutoBI Studio on Streamlit Cloud](https://autobi-studio-cue42wgvkbvzxnvbcukdxs.streamlit.app/)

---

## ✨ Key Capabilities

### 1. Dual-Mode Multi-Tenancy & Isolation
* **Individual Personal Sandboxes:** Self-serve registration auto-provisions a private `ind_<hash>` workspace backed by its own isolated DuckDB file.
* **Organization Team Workspaces:** Shared company workspaces with role-based team invites (`OWNER`, `ANALYST`, `VIEWER`).
* **Zero-Retention Mode:** Optional **Auto-Wipe on Logout** and one-click workspace nuke permanently erase tenant DuckDB files.

### 2. Zero-Touch Data Engineering & Reconciliation
* **Multi-Table CSV Ingestion:** Upload multiple CSVs into named tables (e.g., `sales`, `customers`, `orders`) with automatic `JOIN` key discovery.
* **Automated PII Shield:** Detects and SHA-256 hashes sensitive PII columns before storage.
* **Deterministic Cleaning & Pandera Reconciliation:** Deduplicates rows, quarantines malformed records, and verifies 100% row/metric reconciliation.
* **Formula Injection Defense:** Neutralizes CSV/Excel formula payloads (`=`, `+`, `-`, `@`) while preserving numeric values.

### 3. Power BI-Style Interactive Canvas
* **Global Multi-Select Slicers:** Auto-detected categorical filters dynamically cross-filter all KPI cards and pinned visuals via `sqlglot`-verified SQL.
* **Executive KPI Strip:** Real-time filtered record counts, totals, and averages.
* **Persistent Dashboards:** Pin charts to a 2-column grid and save dashboards directly to the tenant's isolated database.

### 4. Schema-Only Multi-Table AI Agent
* **Zero Raw-Data Leakage:** Only table schemas, data types, summary statistics, and detected table relationships are sent to Gemini.
* **Self-Healing LangGraph Workflow:** Generates DuckDB SQL (including multi-table `JOIN`s), validates read-only AST safety with `sqlglot`, and auto-retries on SQL errors.

### 5. Defense-in-Depth Security & CI/CD
* **Auth & RBAC:** `bcrypt` password hashing, revocable JWT sessions, and strict API + UI role enforcement (`VIEWER` accounts are locked to read-only saved dashboards).
* **Abuse Protection:** In-memory sliding-window rate limiting on auth and AI endpoints, 25 MB upload caps, HTTP security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`), and append-only tenant audit logs.
* **Automated Verification:** GitHub Actions CI runs syntax checks and `pytest` suites on every push and PR, enforced by `main` branch protection.

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    UI["Streamlit Frontend<br/>(Auth, Slicers, KPIs, AI Studio)"] -->|JWT + HTTPS| API["FastAPI Backend<br/>(RBAC, Rate Limiter, Security Headers)"]
    API --> PIPE["Data Pipeline<br/>(PII SHA-256, Sanitizer, Pandera)"]
    API --> AGENT["LangGraph + Gemini Agent<br/>(Schema-Only Metadata + Relationships)"]
    AGENT -->|Generated SQL| GUARD["sqlglot Read-Only AST Guardrail"]
    PIPE --> DB[("Isolated Tenant DuckDB<br/>tenant_id.duckdb")]
    GUARD --> DB
```

---

## ⚡ Quick Start (Local Development)

### 1. Clone & Install
```bash
git clone https://github.com/nabhi0507-dev/autobi-studio.git
cd autobi-studio
python -m venv .venv
# Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment
Create a `.env` file in the repository root:
```env
JWT_SECRET_KEY=replace-with-a-strong-random-secret
GEMINI_API_KEY=your-gemini-api-key
GEMINI_MODEL=gemini-2.5-flash
```

### 3. Run Backend & Frontend
```bash
# Terminal 1 — FastAPI Backend
uvicorn app.main:app --app-dir backend --reload --port 8000

# Terminal 2 — Streamlit Frontend
streamlit run frontend/app.py
```

### 4. Run the Test Suite
```bash
PYTHONPATH=backend pytest backend/tests/ -v
```
