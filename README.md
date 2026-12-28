# AutoBI Studio — Zero-Touch, Multi-Tenant Autonomous BI Platform

[![Live Demo](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://autobi-studio-cue42wgvkbvzxnvbcukdxs.streamlit.app/)

**AutoBI Studio** is a security-first, zero-touch Business Intelligence and autonomous data engineering platform. Companies upload raw CSV datasets and the system automatically detects/masks PII, cleans and reconciles data deterministically with **100% mathematical verification**, isolates each tenant in its own sandboxed **DuckDB** workspace, and delivers both a **Power BI-style No-Code Visual Builder** and a **Schema-Only LangGraph + Gemini AI Agent**—without ever sending raw rows to the LLM.

---

## Core Architecture & Security Pillars

### 1. Strict Multi-Tenant Data Isolation
* **Database-per-Tenant:** Every company/workspace gets an isolated DuckDB file (`workspaces/{tenant_id}/analytics.duckdb`) with path-traversal protection.
* **Sandboxed Query Execution:** Read connections enforce `SET enable_external_access = false` and `SET lock_configuration = true` to block file-system escape (`read_csv`, `ATTACH`, `COPY`).
* **Zero-Retention & One-Click Wipe:** Supports **Auto-Wipe on Logout** and `DELETE /workspace/nuke` to permanently delete a tenant's database and workspace directory.

### 2. Zero Raw-Data Leakage & AI Guardrails
* **Schema-Only LLM Context:** The LangGraph + Gemini agent receives only table schemas, column data types, and safe summary statistics—**zero raw customer or financial rows** ever leave the tenant database.
* **Automated Column-Level PII Shield:** Automatically detects sensitive columns (emails, phone numbers, SSNs, Aadhaar/PAN, card numbers, names, addresses) via header patterns + value regex and SHA-256 hashes them before storage.
* **`sqlglot` AST Guardrails:** Every query is parsed into an Abstract Syntax Tree before execution. Only single, read-only `SELECT` queries against `clean_data` are allowed (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `COPY`, `ATTACH`, `PRAGMA`, and unauthorized table access are blocked).

### 3. 100% Deterministic Preprocessing & Reconciliation
* **Immutable Bronze → Silver Layer:** Raw uploads are preserved in `raw_data`, cleaned records go to `clean_data`, and invalid/all-null rows are routed to `quarantine_rows` (never silently dropped).
* **Mathematical Reconciliation (Pandera + Pandas):** Every upload must pass exact row and numeric sum conservation checks before unlocking analytics:
  * `Raw Rows == Clean Rows + Exact Duplicates Removed + Quarantined Rows`
  * `Sum(Clean + Quarantine Numeric Columns) == Sum(Deduplicated Raw Numeric Columns)`

### 4. Zero-Trust Auth, RBAC & Audit Trail
* **JWT Authentication & Session Revocation:** Short-lived HS256 JWTs with bcrypt password hashing and instant session revocation (`/auth/logout`, `/auth/revoke-all`).
* **Role-Based Access Control (RBAC):** Strict `Owner`, `Analyst`, and `Viewer` permissions across upload, query, dashboard save, audit log, and workspace wipe endpoints.
* **Append-Only Audit Trail:** Every login, invite, upload, SQL query, visual build, and AI prompt is logged per tenant in `audit_logs`.

---


## Live Studio Preview

### 1. Zero-Touch Ingestion, PII Shield & 100% Reconciliation
![Upload and Cleaning Audit](images/Screenshot%202026-12-28%20235446.png)

### 2. Power BI-Style No-Code Visual Builder & Pinned Canvas
![Power BI Visual Builder](images/Screenshot%202026-12-28%20235500.png)

### 3. Schema-Only LangGraph + Gemini BI Agent
![AI Prompt-to-Dashboard](images/Screenshot%202026-12-28%20235509.png)

### 4. Security & Append-Only Audit Trail
![Security and Audit Trail](images/Screenshot%202026-12-28%20235532.png)



---

## System Request Flow

```text
[User Browser (Streamlit + Plotly Studio)]
   │
   ▼
[FastAPI Auth (JWT + RBAC) & Tenant Middleware]
   ├─► Resolves isolated path: workspaces/{tenant_id}/analytics.duckdb
   │
   ├──► [Upload & Autonomous Cleaning Pipeline]
   │      1. PII Shield detects & SHA-256 hashes sensitive columns
   │      2. Deterministic Cleaner -> raw_data (Bronze), clean_data (Silver), quarantine_rows
   │      3. Pandera Reconciliation verifies 100% row & numeric sum conservation
   │      4. Persists tables into isolated per-tenant DuckDB + logs audit event
   │
   ├──► [Power BI Visual Builder & Saved Dashboards]
   │      1. Compiles dropdown selections (X, Y, Aggregation, Slicers) to safe SQL
   │      2. sqlglot AST validator enforces read-only SELECT on clean_data
   │      3. Renders Plotly visuals, pins to canvas, and saves layouts per tenant
   │
   └──► [Prompt-to-Dashboard Pipeline (LangGraph + Gemini)]
          1. Profiler sends schema metadata ONLY to LangGraph + Gemini
          2. Agent generates DuckDB SQL + Plotly spec + executive summary
          3. sqlglot AST validator + self-healing retry loop (up to 2 retries)
          4. Sandboxed DuckDB executes query -> returns chart + verified SQL
          
