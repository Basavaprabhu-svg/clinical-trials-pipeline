# Clinical Trials Data Pipeline and Dashboard

### Global Diabetes Research Analysis

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![AWS S3](https://img.shields.io/badge/AWS-S3-569A31)
![MySQL](https://img.shields.io/badge/MySQL-8.0-4479A1?logo=mysql&logoColor=white)
![Power BI](https://img.shields.io/badge/Power%20BI-Dashboard-F2C811)
![GitHub Actions](https://img.shields.io/badge/CI%2FCD-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)

An end-to-end ETL pipeline and analytics solution that tracks global diabetes clinical trials. Data is extracted from the **ClinicalTrials.gov API v2**, staged in **AWS S3**, modeled in a **normalized 7-table MySQL (3NF) database**, refreshed weekly with **GitHub Actions**, and visualized in **Power BI**.

| 24,834 | 405,865 | 7 | ~124.3M |
| :---: | :---: | :---: | :---: |
| Diabetes trials | Rows loaded | Normalized tables | Reported participants |

---

## Table of Contents

- [Dashboard Preview](#dashboard-preview)
- [Architecture](#architecture)
- [Tech Stack](#tech-stack)
- [Dataset Snapshot](#dataset-snapshot)
- [Key Insights](#key-insights)
- [Engineering Decisions](#engineering-decisions)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Limitations and Roadmap](#limitations-and-roadmap)

---

## Dashboard Preview

### Page 1: Executive Overview

![Executive Overview](dashboard/page1_overview.png)

### Page 2: Sponsors, Geography and Conditions

![Sponsors and Geography](dashboard/page2_sponsors_geo.png)

---

## Architecture

```mermaid
flowchart TD
    A["ClinicalTrials.gov API v2"] -->|"src/extract.py: paginated JSON extraction"| B[("AWS S3 raw layer")]
    B -->|"src/transform.py: Pandas cleaning and 3NF normalization"| C[("AWS S3 cleaned layer")]
    C -->|"src/quality_checks.py: automated checks and report"| D{"Quality gate"}
    D -->|"src/load.py: transactional, idempotent upserts"| E[("MySQL 8.0: 7 tables")]
    E -->|"Import mode"| F["Power BI: 2-page dashboard"]
```

| Stage | Output |
| :--- | :--- |
| Extract | `raw/run_date=YYYY-MM-DD/studies.json` (region `ap-south-1`) |
| Transform | `cleaned/run_date=YYYY-MM-DD/*.csv` |
| Validate | Markdown data quality report |
| Load | `clinical_trials_db` |
| Analyze | `sql/analytics_queries.sql` used as the validation benchmark for Power BI |

> Scheduled GitHub Actions runs stop after the quality checks (`--skip-load`). Loading into MySQL is run locally.

---

## Tech Stack

| Layer | Tools and Practices |
| :--- | :--- |
| **Extraction and Transformation** | Python 3.12, `requests`, `pandas`, `boto3` |
| **Cloud Storage and Security** | AWS S3 with Hive-style `run_date=` partitioning, least-privilege IAM, `.env` and GitHub Secrets |
| **Database and SQL** | MySQL (InnoDB), 3NF schema, foreign keys, indexes, CTEs, window functions (`RANK`, `LAG`, running `SUM`) |
| **Reliability and CI/CD** | Idempotent upserts, single-transaction rollback, `pytest` unit tests, weekly GitHub Actions schedule (`cron: "0 6 * * 1"`) |
| **BI and Visualization** | Power BI Desktop, Import mode, centralized `_Measures` DAX table, synced slicers |

---

## Dataset Snapshot

**Run date:** 2026-12-31

### Tables

| Table | Role | Rows |
| :--- | :--- | ---: |
| `studies` | Core entity table, one row per trial | 24,834 |
| `sponsors` | Unique sponsor lookup | 10,231 |
| `study_sponsors` | Many-to-many junction (`LEAD` / `COLLABORATOR`) | 41,389 |
| `conditions` | Unique medical condition lookup | 7,747 |
| `study_conditions` | Many-to-many junction | 50,570 |
| `locations` | Unique `(facility, city, state, country)` lookup | 92,526 |
| `study_locations` | Many-to-many junction | 178,568 |
| **Total** | | **405,865** |

### Headline KPIs

All figures are validated between MySQL and Power BI.

| Metric | Value |
| :--- | ---: |
| Total diabetes trials | 24,834 |
| Recruiting trials | 1,972 (7.9%) |
| Completed trials | 15,531 (62.5%) |
| Phase 3 trials, including combined phases | 2,519 (10.1%) |
| Total reported enrollment | 124,294,040 |
| Average enrollment | 5,047.3 |
| Median enrollment | 80.0 |
| Start year range | 1969 to 2030 |

The trend chart is filtered to 2000 through 2026 to exclude sparse legacy and future-planned records.

---

## Key Insights

- **Enrollment is heavily right-skewed.** The average is **5,047.3** while the median is only **80.0**, driven by large observational and registry studies. The median should always accompany the mean when describing trial cohorts.
- **Leading countries by unique trials** are the **United States, China and Canada**. Counts use `COUNT(DISTINCT nct_id)` so that multi-site studies are not over-counted.
- **Top lead sponsors** are **Novo Nordisk A/S, AstraZeneca, and Eli Lilly and Company**.
- **Most frequent condition labels** are **Diabetes Mellitus (Type 2), Diabetes, and Type 2 Diabetes**. The overlap between these labels reflects naming variation in the source registry.

---

## Engineering Decisions

### Idempotent reruns
`studies` uses `INSERT ... ON DUPLICATE KEY UPDATE`, so changes in status and enrollment refresh in place. In `locations`, missing `facility`, `city`, `state` and `country` values are stored as `''` instead of `NULL`, because MySQL allows repeated `NULL` values inside a composite `UNIQUE` index.

### Atomic loads
All 7 tables load inside a single transaction, with `commit()` at the end and `rollback()` on error. A failed batch never leaves the database half-loaded.

### No many-to-many fan-out
Country, sponsor and condition metrics use `COUNT(DISTINCT nct_id)` or `DISTINCTCOUNT(...)` rather than `COUNT(*)`, since one study can span dozens of sites (178,568 study-site records across 24,834 studies).

### Cost-conscious automation
GitHub Actions first runs the unit tests (`pytest -v`) as a fast gate, then executes `python -m src.main --skip-load`. This keeps AWS S3 refreshed weekly without paying for cloud MySQL hosting.

---

## Project Structure

```text
clinical-trials-pipeline/
├── .github/workflows/weekly_pipeline.yml   # Weekly workflow (Mondays 06:00 UTC)
├── config/settings.py                      # Environment config and logging
├── dashboard/                              # Power BI file (.pbix) and screenshots
├── reports/                                # Auto-generated data quality reports
├── sql/
│   ├── schema.sql                          # 7-table 3NF MySQL DDL
│   └── analytics_queries.sql               # Validation and window-function queries
├── src/
│   ├── extract.py                          # API v2 to S3 raw/
│   ├── transform.py                        # Cleaning and normalization to S3 cleaned/
│   ├── quality_checks.py                   # Quality checks and report writer
│   ├── load.py                             # Idempotent MySQL batch loader
│   └── main.py                             # Single-command orchestrator
├── tests/                                  # pytest unit tests
└── requirements.txt
```

---

## Getting Started

### Prerequisites

- Python 3.12
- MySQL 8.0
- An AWS account with an S3 bucket and IAM credentials
- Power BI Desktop

### 1. Clone and install

```bash
git clone https://github.com/Basavaprabhu-svg/clinical-trials-pipeline.git
cd clinical-trials-pipeline
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # macOS / Linux
pip install -r requirements.txt
```

### 2. Configure environment variables

Create a `.env` file in the project root:

```env
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
AWS_REGION=
S3_BUCKET_NAME=
DB_HOST=
DB_PORT=
DB_USER=
DB_PASSWORD=
DB_NAME=
```

### 3. Create the database schema

```bash
mysql -u root -p < sql/schema.sql
```

### 4. Run tests and the pipeline

```bash
pytest -v
python -m src.main
```

Add `--max-pages 2` to the second command for a quick test pull.

### 5. Validate and visualize

Run the queries in `sql/analytics_queries.sql` using MySQL Workbench, then refresh `dashboard/clinical_trials_dashboard.pbix`.

---

## Limitations and Roadmap

| Current Limitation | Detail and Next Step |
| :--- | :--- |
| **Local serving layer** | The cloud runner cannot reach a local MySQL instance. Moving to a managed database such as AWS RDS would enable fully automated end-to-end loading. |
| **Single-direction filtering** | Power BI relationships are kept single-direction (`1:*`) to avoid ambiguous filter paths. `studies`-level slicers filter all visuals on both pages, but selecting a country or sponsor bar intentionally does not cross-filter the KPI cards. |
| **Naming variants** | Sponsor and condition names can vary in spelling or organizational form. An entity-resolution mapping table is planned. |
| **Single therapeutic area** | The project is scoped to diabetes. Other conditions can be pulled with `python -m src.main --condition "<term>"`. |