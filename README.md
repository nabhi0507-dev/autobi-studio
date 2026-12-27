# AutoBI Studio — Zero-Touch, Multi-Tenant Autonomous BI Platform

**AutoBI Studio** is a security-first, zero-touch Business Intelligence and autonomous data engineering platform. Companies upload raw CSV datasets and the system automatically detects/masks PII, cleans and reconciles data deterministically with **100% mathematical verification**, isolates each tenant in its own sandboxed **DuckDB** workspace, and enables **Prompt-to-Dashboard** analytics via **LangGraph + Gemini** without ever sending raw rows to the LLM.

---

## Core Architecture & Security Pillars

### 1. Strict Multi-Tenant Data Isolation
* **Database-per-Tenant:** Every company/workspace gets an isolated DuckDB file (`workspaces/{tenant_id}/analytics.duckdb`) with path-traversal protection.
* **Sandboxed Query Execution:** Read connections enforce `SET enable_external_access = false` and `SET lock_configuration = true` to block file-system escape (`read_csv`, `ATTACH`, `COPY`).
* **One-Click Workspace Wipe:** `DELETE /workspace/nuke` permanently deletes a tenant's database and workspace directory.

### 2. Zero Raw-Data Leakage & AI Guardrails
* **Schema-Only LLM Context:** The AI agent receives only table schemas, column data types, and safe summary statistics—**zero raw customer or financial rows** ever leave the tenant database.
* **Automated Column-Level PII Shield:** Automatically detects sensitive columns (emails, phone numbers, SSNs, Aadhaar/PAN, card numbers, names, addresses) via header patterns + value regex and SHA-256 hashes them before storage.
* **`sqlglot` AST Guardrails:** Every query is parsed into an Abstract Syntax Tree before execution. Only single, read-only `SELECT` queries against `clean_data` are allowed (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `COPY`, `ATTACH`, `PRAGMA`, and unauthorized table access are blocked).

### 3. 100% Deterministic Preprocessing & Reconciliation
* **Immutable Bronze → Silver Layer:** Raw uploads are preserved in `raw_data`, cleaned records go to `clean_data`, and invalid/all-null rows are routed to `quarantine_rows` (never silently dropped).
* **Mathematical Reconciliation (Pandera + Pandas):** Every upload must pass exact row and numeric sum conservation checks before unlocking analytics:
  * `Raw Rows == Clean Rows + Exact Duplicates Removed + Quarantined Rows`
  * `Sum(Clean + Quarantine Numeric Columns) == Sum(Deduplicated Raw Numeric Columns)`

---

## System Request Flow

```text
[Owner Browser]
   │
   ▼
[FastAPI Auth & Tenant Middleware]
   ├─► Resolves isolated path: workspaces/{tenant_id}/analytics.duckdb
   │
   ├──► [Upload & Autonomous Cleaning Pipeline]
   │      1. PII Shield detects & hashes sensitive columns
   │      2. Deterministic Cleaner -> raw_data (Bronze), clean_data (Silver), quarantine_rows
   │      3. Pandera Reconciliation verifies 100% row & numeric sum conservation
   │      4. Persists tables into isolated per-tenant DuckDB
   │
   └──► [Prompt-to-Dashboard Pipeline (Phase 2)]
          1. Profiler sends schema metadata ONLY to LangGraph + Gemini
          2. Agent generates DuckDB SQL + Plotly JSON spec + executive summary
          3. sqlglot AST validator enforces read-only SELECT on clean_data
          4. Sandboxed DuckDB executes query -> returns chart + verified SQL