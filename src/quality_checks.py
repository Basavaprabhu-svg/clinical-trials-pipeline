import argparse
import io
import json
import os
import re
from datetime import datetime, timezone

import boto3
import pandas as pd

from config.settings import (
    AWS_REGION,
    S3_BUCKET_NAME,
    S3_CLEANED_PREFIX,
    get_logger,
)

logger = get_logger(__name__)

TABLE_NAMES = ["studies", "study_sponsors", "study_conditions", "study_locations"]


def get_latest_cleaned_run_date(s3_client) -> str:
    """Finds the most recent run_date folder inside s3://<bucket>/cleaned/."""
    response = s3_client.list_objects_v2(
        Bucket=S3_BUCKET_NAME, Prefix=f"{S3_CLEANED_PREFIX}/run_date="
    )
    dates = set()
    for obj in response.get("Contents", []):
        match = re.search(r"run_date=(\d{4}-\d{2}-\d{2})", obj["Key"])
        if match:
            dates.add(match.group(1))
    if not dates:
        raise FileNotFoundError(
            f"No cleaned files found under s3://{S3_BUCKET_NAME}/{S3_CLEANED_PREFIX}/"
        )
    return sorted(dates)[-1]


def download_cleaned_tables(s3_client, run_date: str) -> dict[str, pd.DataFrame]:
    """Downloads the 4 cleaned CSVs for a given run_date from S3 into DataFrames."""
    tables = {}
    for name in TABLE_NAMES:
        s3_key = f"{S3_CLEANED_PREFIX}/run_date={run_date}/{name}.csv"
        logger.info(f"Reading s3://{S3_BUCKET_NAME}/{s3_key}")
        obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=s3_key)
        tables[name] = pd.read_csv(io.BytesIO(obj["Body"].read()))
    return tables


def evaluate_quality(tables: dict[str, pd.DataFrame], run_date: str) -> dict:
    """Runs critical assertions and computes profiling metrics across all 4 tables."""
    df_studies = tables["studies"]
    df_sponsors = tables["study_sponsors"]
    df_conditions = tables["study_conditions"]
    df_locations = tables["study_locations"]

    checks = []

    def record_check(name: str, passed: bool, details: str, critical: bool = True):
        checks.append(
            {
                "check": name,
                "status": "PASS" if passed else ("FAIL" if critical else "WARN"),
                "critical": critical,
                "details": details,
            }
        )

    # 1. Non-empty studies table
    study_count = len(df_studies)
    record_check("studies_not_empty", study_count > 0, f"{study_count:,} study rows found")

    # 2. Primary key uniqueness & non-null
    null_nct = int(df_studies["nct_id"].isna().sum())
    dup_nct = int(df_studies["nct_id"].duplicated().sum())
    record_check(
        "nct_id_unique_and_not_null",
        null_nct == 0 and dup_nct == 0,
        f"nulls={null_nct}, duplicates={dup_nct}",
    )

    # 3. Valid NCT ID format (e.g., NCT01234567)
    invalid_nct = int((~df_studies["nct_id"].astype(str).str.match(r"^NCT\d+$")).sum())
    record_check(
        "nct_id_valid_format",
        invalid_nct == 0,
        f"invalid_format_count={invalid_nct}",
    )

    # 4. Referential integrity: child tables must only reference existing studies
    valid_ids = set(df_studies["nct_id"].dropna())
    for child_name in ["study_sponsors", "study_conditions", "study_locations"]:
        child_df = tables[child_name]
        orphans = int((~child_df["nct_id"].isin(valid_ids)).sum()) if not child_df.empty else 0
        record_check(
            f"fk_integrity_{child_name}",
            orphans == 0,
            f"orphan_rows={orphans}",
        )

    # 5. Non-negative enrollment counts
    neg_enroll = int((df_studies["enrollment_count"].dropna() < 0).sum())
    record_check(
        "enrollment_non_negative",
        neg_enroll == 0,
        f"negative_enrollment_rows={neg_enroll}",
    )

    # Informational profiling: null rates & date precision breakdown
    null_rates = {}
    for col in ["brief_title", "overall_status", "phase", "enrollment_count", "start_date", "completion_date"]:
        pct = round(float(df_studies[col].isna().mean() * 100), 2) if study_count > 0 else 0.0
        null_rates[col] = pct

    date_precision_counts = (
        df_studies["start_date_precision"].value_counts(dropna=False).to_dict()
        if study_count > 0
        else {}
    )

    critical_failures = [c for c in checks if c["status"] == "FAIL"]

    return {
        "run_date": run_date,
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "overall_status": "PASS" if not critical_failures else "FAIL",
        "row_counts": {name: int(len(df)) for name, df in tables.items()},
        "checks": checks,
        "study_null_rates_pct": null_rates,
        "start_date_precision_breakdown": {str(k): int(v) for k, v in date_precision_counts.items()},
    }


def format_markdown_report(report: dict) -> str:
    """Converts the quality report dictionary into a readable Markdown summary."""
    lines = [
        f"# Data Quality Summary Report — {report['run_date']}",
        "",
        f"**Overall Status:** `{report['overall_status']}`  ",
        f"**Checked At (UTC):** {report['checked_at_utc']}",
        "",
        "## Row Counts",
        "| Table | Row Count |",
        "| :--- | ---: |",
    ]
    for table, count in report["row_counts"].items():
        lines.append(f"| `{table}` | {count:,} |")

    lines.extend(
        [
            "",
            "## Quality Checks",
            "| Check | Status | Details |",
            "| :--- | :---: | :--- |",
        ]
    )
    for c in report["checks"]:
        lines.append(f"| `{c['check']}` | **{c['status']}** | {c['details']} |")

    lines.extend(
        [
            "",
            "## Studies Table — Null Rates (%)",
            "| Column | Null % |",
            "| :--- | ---: |",
        ]
    )
    for col, pct in report["study_null_rates_pct"].items():
        lines.append(f"| `{col}` | {pct:.2f}% |")

    lines.extend(
        [
            "",
            "## Start Date Precision Breakdown",
            "| Precision | Study Count |",
            "| :--- | ---: |",
        ]
    )
    for prec, cnt in report["start_date_precision_breakdown"].items():
        lines.append(f"| `{prec}` | {cnt:,} |")

    return "\n".join(lines) + "\n"


def save_reports(s3_client, report: dict, run_date: str) -> None:
    """Saves Markdown report locally in reports/ and uploads JSON report to S3."""
    os.makedirs("reports", exist_ok=True)
    local_md_path = os.path.join("reports", f"quality_report_{run_date}.md")
    md_content = format_markdown_report(report)

    with open(local_md_path, "w", encoding="utf-8") as f:
        f.write(md_content)
    logger.info(f"Saved local Markdown report: {local_md_path}")

    s3_key = f"{S3_CLEANED_PREFIX}/run_date={run_date}/quality_report.json"
    s3_client.put_object(
        Bucket=S3_BUCKET_NAME,
        Key=s3_key,
        Body=json.dumps(report, indent=2).encode("utf-8"),
        ContentType="application/json",
    )
    logger.info(f"Uploaded JSON report to s3://{S3_BUCKET_NAME}/{s3_key}")


def run_quality_checks(run_date: str | None = None) -> dict:
    """Orchestrates downloading cleaned CSVs, running checks, and saving reports."""
    s3_client = boto3.client("s3", region_name=AWS_REGION)
    target_date = run_date or get_latest_cleaned_run_date(s3_client)
    logger.info(f"Running data quality checks for run_date={target_date}")

    tables = download_cleaned_tables(s3_client, target_date)
    report = evaluate_quality(tables, target_date)
    save_reports(s3_client, report, target_date)

    for c in report["checks"]:
        logger.info(f"[{c['status']}] {c['check']}: {c['details']}")

    if report["overall_status"] != "PASS":
        raise RuntimeError(
            f"Data quality checks FAILED for run_date={target_date}. Check report for details."
        )

    logger.info("All critical data quality checks PASSED.")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run data quality checks on cleaned S3 CSVs.")
    parser.add_argument("--run-date", default=None, help="Specific YYYY-MM-DD run_date (default: latest)")
    args = parser.parse_args()

    run_quality_checks(run_date=args.run_date)