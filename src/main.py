import argparse
import re
import time

from config.settings import DEFAULT_CONDITION, get_logger
from src.extract import run_extract
from src.load import run_load
from src.quality_checks import run_quality_checks
from src.transform import run_transform

logger = get_logger(__name__)


def extract_run_date_from_key(s3_key: str) -> str | None:
    """Extracts YYYY-MM-DD from an S3 key like raw/run_date=2026-12-31/studies.json."""
    match = re.search(r"run_date=(\d{4}-\d{2}-\d{2})", s3_key)
    return match.group(1) if match else None


def run_pipeline(
    condition: str = DEFAULT_CONDITION,
    max_pages: int | None = None,
    skip_load: bool = False,
    run_date: str | None = None,
) -> None:
    """Runs the end-to-end clinical trials pipeline in sequence."""
    start_time = time.time()
    target_date = run_date

    logger.info(
        f"=== Pipeline started | condition='{condition}' | "
        f"max_pages={max_pages} | skip_load={skip_load} ==="
    )

    # Step 1: Extract raw JSON from ClinicalTrials.gov API v2 -> S3 raw/
    if target_date is None:
        logger.info("--- Step 1/4: Extract ---")
        raw_s3_key = run_extract(condition=condition, max_pages=max_pages)
        target_date = extract_run_date_from_key(raw_s3_key)
        logger.info(f"Using snapshot run_date={target_date} for downstream steps.")
    else:
        logger.info(f"--- Step 1/4: Extract skipped (reprocessing run_date={target_date}) ---")

    # Step 2: Transform raw JSON -> 4 cleaned CSVs in S3 cleaned/
    logger.info("--- Step 2/4: Transform ---")
    run_transform(run_date=target_date)

    # Step 3: Validate data quality & save summary reports (halts on critical failure)
    logger.info("--- Step 3/4: Quality Checks ---")
    run_quality_checks(run_date=target_date)

    # Step 4: Load cleaned CSVs -> local MySQL (skipped in GitHub Actions)
    if skip_load:
        logger.info("--- Step 4/4: MySQL Load skipped (--skip-load enabled) ---")
    else:
        logger.info("--- Step 4/4: Load into MySQL ---")
        run_load(run_date=target_date)

    elapsed = time.time() - start_time
    logger.info(f"=== Pipeline finished successfully in {elapsed:.1f}s (run_date={target_date}) ===")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the Clinical Trials ETL pipeline.")
    parser.add_argument(
        "--condition",
        default=DEFAULT_CONDITION,
        help="Medical condition to query (default: diabetes)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Limit API pages fetched (useful for fast test runs)",
    )
    parser.add_argument(
        "--skip-load",
        action="store_true",
        help="Stop after S3 upload and quality checks (used by GitHub Actions)",
    )
    parser.add_argument(
        "--run-date",
        default=None,
        help="Skip extraction and reprocess an existing YYYY-MM-DD S3 snapshot",
    )
    args = parser.parse_args()

    run_pipeline(
        condition=args.condition,
        max_pages=args.max_pages,
        skip_load=args.skip_load,
        run_date=args.run_date,
    )